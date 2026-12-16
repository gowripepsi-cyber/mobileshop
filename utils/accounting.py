import datetime
from models import (
    Account, JournalEntry, JournalLine, BankAccount, CashTransaction, BankTransaction,
    SalesMaster, SalesReturnMaster, PurchaseMaster, PurchaseReturnMaster,
    ServiceJob, Payment, Expense, StaffSalaryPayment, Product, Customer, Supplier,
    StockAdjustment, DirectTransaction, FundTransfer, MoneyTransfer, ExistingStockMaster, Setting
)


DEFAULT_ACCOUNTS = [
    ("1001", "Cash in Hand", "Asset", "Current Assets"),
    ("1002", "Bank Accounts", "Asset", "Current Assets"),
    ("1100", "Accounts Receivable", "Asset", "Current Assets"),
    ("1200", "Inventory Asset", "Asset", "Current Assets"),
    ("1300", "Input GST Credit (ITC)", "Asset", "Duties & Taxes"),
    ("2001", "Accounts Payable", "Liability", "Current Liabilities"),
    ("2100", "Output GST Payable", "Liability", "Duties & Taxes"),
    ("3001", "Owner's Equity / Capital", "Equity", "Capital Account"),
    ("4001", "Sales Revenue", "Revenue", "Direct Income"),
    ("4002", "Service & Repair Income", "Revenue", "Direct Income"),
    ("4003", "Other Direct Income", "Revenue", "Indirect Income"),
    ("5001", "Cost of Goods Sold (COGS)", "Expense", "Direct Expenses"),
    ("5100", "Operating Expenses", "Expense", "Indirect Expenses"),
    ("5200", "Staff Salaries & Wages", "Expense", "Indirect Expenses"),
    ("5300", "Inventory Shrinkage & Damage", "Expense", "Indirect Expenses"),
    ("5900", "Round Off & Adjustments", "Expense", "Indirect Expenses"),
]


def ensure_default_accounts(session):
    existing_codes = {a.code for a in session.query(Account).all()}
    for code, name, acct_type, parent_name in DEFAULT_ACCOUNTS:
        if code not in existing_codes:
            by_name = session.query(Account).filter_by(name=name).first()
            if not by_name:
                session.add(Account(
                    code=code, name=name, account_type=acct_type,
                    parent_name=parent_name, is_system=True, opening_balance=0.0
                ))
    session.flush()


def _account_by_code(session, code_or_id):
    if isinstance(code_or_id, int):
        return session.query(Account).get(code_or_id)
    acct = session.query(Account).filter_by(code=str(code_or_id)).first()
    if not acct:
        ensure_default_accounts(session)
        acct = session.query(Account).filter_by(code=str(code_or_id)).first()
    return acct


def delete_journal_voucher(session, ref_type: str, ref_id: int):
    if not ref_type or ref_id is None:
        return
    entries = session.query(JournalEntry).filter_by(ref_type=ref_type, ref_id=ref_id).all()
    for e in entries:
        session.delete(e)
    session.flush()


def post_journal_voucher(session, tx_date, voucher_type: str, narration: str, lines,
                         ref_type: str = None, ref_id: int = None,
                         created_by: str = "system", replace_existing: bool = True):
    """Create a balanced double-entry JournalEntry + JournalLine rows."""
    from database import generate_next_journal_number
    if replace_existing and ref_type and ref_id is not None:
        delete_journal_voucher(session, ref_type, ref_id)

    clean_lines = []
    tot_dr = 0.0
    tot_cr = 0.0
    for acct_ref, dr, cr, note in lines:
        d_val = round(float(dr or 0.0), 2)
        c_val = round(float(cr or 0.0), 2)
        if d_val <= 0.0001 and c_val <= 0.0001:
            continue
        acct = _account_by_code(session, acct_ref)
        if not acct:
            raise ValueError(f"Account '{acct_ref}' not found.")
        clean_lines.append((acct.id, d_val, c_val, note))
        tot_dr = round(tot_dr + d_val, 2)
        tot_cr = round(tot_cr + c_val, 2)

    if not clean_lines:
        return None

    diff = round(tot_dr - tot_cr, 2)
    if abs(diff) > 0.05:
        raise ValueError(f"Unbalanced journal entry ({voucher_type}): Dr={tot_dr:.2f}, Cr={tot_cr:.2f}")
    if abs(diff) > 0:
        adj_acct = _account_by_code(session, "5900")
        if diff > 0:
            clean_lines.append((adj_acct.id, 0.0, abs(diff), "Rounding balance"))
            tot_cr = round(tot_cr + abs(diff), 2)
        else:
            clean_lines.append((adj_acct.id, abs(diff), 0.0, "Rounding balance"))
            tot_dr = round(tot_dr + abs(diff), 2)

    entry = JournalEntry(
        entry_number=generate_next_journal_number(session),
        date=tx_date or datetime.date.today(),
        voucher_type=voucher_type,
        narration=narration,
        ref_type=ref_type,
        ref_id=ref_id,
        total_amount=max(tot_dr, tot_cr),
        created_by=created_by,
    )
    session.add(entry)
    session.flush()
    for acct_id, d_val, c_val, note in clean_lines:
        session.add(JournalLine(
            entry_id=entry.id, account_id=acct_id, debit=d_val, credit=c_val, line_note=note
        ))
    session.flush()
    return entry


def _cash_or_bank_account_code(pay_mode: str) -> str:
    return "1002" if (pay_mode or "").lower() == "bank" else "1001"


def post_sale_voucher(session, sale: SalesMaster, pay_mode: str = "Cash", created_by: str = "system"):
    total = float(sale.total_amount or 0.0)
    tracked_paid = sum(float(p.amount or 0.0) for p in session.query(Payment).filter_by(sales_id=sale.id).all())
    paid = round(max(0.0, float(sale.paid_amount or 0.0) - tracked_paid), 2)
    bal = round(max(0.0, total - paid), 2)
    tax_amt = float(getattr(sale, 'total_gst', 0.0) or 0.0) if getattr(sale, 'gst_enabled', False) else 0.0
    taxable = float(getattr(sale, 'taxable_amount', 0.0) or 0.0)
    if taxable <= 0:
        taxable = max(0.0, total - tax_amt)
    ro = round(total - (taxable + tax_amt), 2)

    lines = [
        (_cash_or_bank_account_code(pay_mode), paid, 0.0, f"Received for {sale.invoice_number}"),
        ("1100", bal, 0.0, f"Receivable {sale.invoice_number}"),
        ("4001", 0.0, taxable, f"Sales {sale.invoice_number}"),
        ("2100", 0.0, tax_amt, f"Output GST {sale.invoice_number}"),
    ]
    if ro > 0.001:
        lines.append(("5900", 0.0, ro, "Round Off / Adj"))
    elif ro < -0.001:
        lines.append(("5900", abs(ro), 0.0, "Round Off / Disc"))

    # Perpetual COGS & Inventory Asset relief
    cogs_amt = 0.0
    for it in (getattr(sale, 'items', None) or []):
        prod = it.product or (session.query(Product).get(it.product_id) if it.product_id else None)
        b_qty = float(it.base_qty if getattr(it, 'base_qty', None) is not None else (it.qty or 0.0))
        cost_unit = float(getattr(prod, 'purchase_price', 0.0) or 0.0) if prod else 0.0
        if b_qty > 0 and cost_unit > 0:
            cogs_amt += b_qty * cost_unit
    cogs_amt = round(cogs_amt, 2)
    if cogs_amt > 0.01:
        lines.append(("5001", cogs_amt, 0.0, f"COGS {sale.invoice_number}"))
        lines.append(("1200", 0.0, cogs_amt, f"Inventory Out {sale.invoice_number}"))

    return post_journal_voucher(
        session, sale.date, "Sales", f"Sales Invoice {sale.invoice_number}",
        lines, ref_type="sale", ref_id=sale.id, created_by=created_by
    )


def post_sales_return_voucher(session, sr: SalesReturnMaster, pay_mode: str = "Cash", created_by: str = "system"):
    total = float(sr.total_amount or 0.0)
    refund = float(sr.refund_amount or 0.0)
    adj = float(sr.balance_deducted or 0.0)
    if abs((refund + adj) - total) > 0.02:
        adj = round(max(0.0, total - refund), 2)
    tax_amt = float(getattr(sr, 'total_gst', 0.0) or 0.0)
    taxable = float(getattr(sr, 'taxable_amount', 0.0) or 0.0)
    if taxable <= 0:
        taxable = max(0.0, total - tax_amt)
    diff = round((refund + adj) - (taxable + tax_amt), 2)
    lines = [
        ("4001", taxable, 0.0, f"Sales Return {sr.return_number}"),
        ("2100", tax_amt, 0.0, f"GST Reversal {sr.return_number}"),
        (_cash_or_bank_account_code(pay_mode), 0.0, refund, f"Refund {sr.return_number}"),
        ("1100", 0.0, adj, f"Credit Adj {sr.return_number}"),
    ]
    if diff > 0.001:
        lines.append(("5900", diff, 0.0, "Return Round Adj"))
    elif diff < -0.001:
        lines.append(("5900", 0.0, abs(diff), "Return Round Adj"))
    cogs_rev = 0.0
    for it in (getattr(sr, 'items', None) or []):
        prod = it.product or (session.query(Product).get(it.product_id) if it.product_id else None)
        b_qty = float(it.base_qty if getattr(it, 'base_qty', None) is not None else (it.qty or 0.0))
        cost_unit = float(getattr(prod, 'purchase_price', 0.0) or 0.0) if prod else 0.0
        if b_qty > 0 and cost_unit > 0:
            cogs_rev += b_qty * cost_unit
    cogs_rev = round(cogs_rev, 2)
    if cogs_rev > 0.01:
        lines.append(("1200", cogs_rev, 0.0, f"Inventory Returned {sr.return_number}"))
        lines.append(("5001", 0.0, cogs_rev, f"COGS Reversal {sr.return_number}"))
    return post_journal_voucher(
        session, sr.date, "CreditNote", f"Sales Return {sr.return_number}",
        lines, ref_type="sales_return", ref_id=sr.id, created_by=created_by
    )


def post_purchase_voucher(session, pur: PurchaseMaster, pay_mode: str = "Cash", created_by: str = "system"):
    total = float(pur.total_amount or 0.0)
    tracked_paid = sum(float(p.amount or 0.0) for p in session.query(Payment).filter_by(purchase_id=pur.id).all())
    paid = round(max(0.0, float(pur.paid_amount or 0.0) - tracked_paid), 2)
    bal = round(max(0.0, total - paid), 2)
    tax_amt = float(getattr(pur, 'total_gst', 0.0) or 0.0) if getattr(pur, 'gst_enabled', False) else 0.0
    taxable = float(getattr(pur, 'taxable_amount', 0.0) or 0.0)
    if taxable <= 0:
        taxable = max(0.0, total - tax_amt)
    ro = round(total - (taxable + tax_amt), 2)

    lines = [
        ("1200", taxable, 0.0, f"Inventory In {pur.invoice_number}"),
        ("1300", tax_amt, 0.0, f"Input ITC {pur.invoice_number}"),
        (_cash_or_bank_account_code(pay_mode), 0.0, paid, f"Paid for {pur.invoice_number}"),
        ("2001", 0.0, bal, f"Payable {pur.invoice_number}"),
    ]
    if ro > 0.001:
        lines.append(("5900", ro, 0.0, "Freight / Round Adj"))
    elif ro < -0.001:
        lines.append(("5900", 0.0, abs(ro), "Discount / Round Adj"))
    return post_journal_voucher(
        session, pur.date, "Purchase", f"Purchase Bill {pur.invoice_number}",
        lines, ref_type="purchase", ref_id=pur.id, created_by=created_by
    )


def post_purchase_return_voucher(session, pr: PurchaseReturnMaster, pay_mode: str = "Cash", created_by: str = "system"):
    total = float(pr.total_amount or 0.0)
    refund = float(pr.refund_received or 0.0)
    adj = float(pr.balance_deducted or 0.0)
    if abs((refund + adj) - total) > 0.02:
        adj = round(max(0.0, total - refund), 2)
    tax_amt = float(getattr(pr, 'total_gst', 0.0) or 0.0)
    taxable = float(getattr(pr, 'taxable_amount', 0.0) or 0.0)
    if taxable <= 0:
        taxable = max(0.0, total - tax_amt)
    diff = round((refund + adj) - (taxable + tax_amt), 2)
    lines = [
        (_cash_or_bank_account_code(pay_mode), refund, 0.0, f"Refund {pr.return_number}"),
        ("2001", adj, 0.0, f"Debit Adj {pr.return_number}"),
        ("1200", 0.0, taxable, f"Inventory Returned {pr.return_number}"),
        ("1300", 0.0, tax_amt, f"ITC Reversal {pr.return_number}"),
    ]
    if diff > 0.001:
        lines.append(("5900", 0.0, diff, "Return Round Adj"))
    elif diff < -0.001:
        lines.append(("5900", abs(diff), 0.0, "Return Round Adj"))
    return post_journal_voucher(
        session, pr.date, "DebitNote", f"Purchase Return {pr.return_number}",
        lines, ref_type="purchase_return", ref_id=pr.id, created_by=created_by
    )


def post_service_voucher(session, job: ServiceJob, created_by: str = "system"):
    total = float(job.total_amount or 0.0)
    if total <= 0:
        return None
    tax_amt = float(getattr(job, 'total_gst', 0.0) or 0.0) if getattr(job, 'gst_enabled', False) else 0.0
    taxable = float(getattr(job, 'taxable_amount', 0.0) or 0.0)
    if taxable <= 0:
        taxable = max(0.0, total - tax_amt)
    diff = round(total - (taxable + tax_amt), 2)
    tracked_paid = sum(float(p.amount or 0.0) for p in session.query(Payment).filter_by(job_id=job.id).all())
    untracked_paid = round(max(0.0, float(job.paid_amount or 0.0) - tracked_paid), 2)
    untracked_bal = round(max(0.0, total - untracked_paid), 2)
    tx_dt = job.created_at.date() if getattr(job, 'created_at', None) else datetime.date.today()
    lines = [
        ("1001", untracked_paid, 0.0, f"Service Cash {job.job_number}"),
        ("1100", untracked_bal, 0.0, f"Service Billed {job.job_number}"),
        ("4002", 0.0, taxable, f"Service Revenue {job.job_number}"),
        ("2100", 0.0, tax_amt, f"Service GST {job.job_number}"),
    ]
    if diff > 0.001:
        lines.append(("4002", 0.0, diff, f"Service Adj {job.job_number}"))
    elif diff < -0.001:
        lines.append(("5900", abs(diff), 0.0, f"Service Adj {job.job_number}"))
    cogs_parts = 0.0
    for pt in (getattr(job, 'parts', None) or []):
        if pt.product_id:
            prod = session.query(Product).get(pt.product_id)
            cost_u = float(getattr(prod, 'purchase_price', 0.0) or 0.0) if prod else 0.0
            cogs_parts += float(pt.qty or 0.0) * cost_u
    cogs_parts = round(cogs_parts, 2)
    if cogs_parts > 0.01:
        lines.append(("5001", cogs_parts, 0.0, f"Service Parts COGS {job.job_number}"))
        lines.append(("1200", 0.0, cogs_parts, f"Service Parts Out {job.job_number}"))
    return post_journal_voucher(
        session, tx_dt, "Service", f"Service Job {job.job_number}",
        lines, ref_type="service", ref_id=job.id, created_by=created_by
    )


def post_fund_transfer_voucher(session, transfer: FundTransfer, created_by: str = "system"):
    amt = float(transfer.amount or 0.0)
    if amt <= 0:
        return None
    src_code = _cash_or_bank_account_code("Bank" if transfer.from_type == "bank" else "Cash")
    dst_code = _cash_or_bank_account_code("Bank" if transfer.to_type == "bank" else "Cash")
    lines = [
        (dst_code, amt, 0.0, f"Contra In ({transfer.from_type} -> {transfer.to_type})"),
        (src_code, 0.0, amt, f"Contra Out ({transfer.from_type} -> {transfer.to_type})"),
    ]
    return post_journal_voucher(
        session, transfer.date, "Contra", transfer.remarks or f"Fund Transfer #{transfer.id}",
        lines, ref_type="fund_transfer", ref_id=transfer.id, created_by=created_by
    )


def post_direct_transaction_voucher(session, dt: DirectTransaction, created_by: str = "system"):
    amt = float(dt.amount or 0.0)
    if amt <= 0:
        return None
    acct_code = _cash_or_bank_account_code("Bank" if dt.account_type == "bank" else "Cash")
    if dt.transaction_type == "deposit":
        lines = [
            (acct_code, amt, 0.0, f"Capital/Owner Deposit: {dt.description}"),
            ("3001", 0.0, amt, f"Owner Equity Contribution: {dt.description}"),
        ]
    else:
        lines = [
            ("3001", amt, 0.0, f"Owner Drawings / Withdrawal: {dt.description}"),
            (acct_code, 0.0, amt, f"Cash/Bank Outflow: {dt.description}"),
        ]
    return post_journal_voucher(
        session, dt.date, "Journal", f"Direct {dt.transaction_type}: {dt.description}",
        lines, ref_type="direct_tx", ref_id=dt.id, created_by=created_by
    )


def post_money_transfer_voucher(session, mt: MoneyTransfer, created_by: str = "system"):
    amt = float(mt.amount or 0.0)
    chg = float(mt.service_charge or 0.0)
    tot = round(amt + chg, 2)
    if tot <= 0:
        return None
    pay_in_code = _cash_or_bank_account_code(mt.payment_mode or "Cash") if mt.status == "Completed" else "1100"
    pay_out_code = _cash_or_bank_account_code(mt.payout_mode or "Bank")
    lines = [
        (pay_in_code, tot, 0.0, f"MT Received {mt.transaction_number}"),
        (pay_out_code, 0.0, amt, f"MT Disbursed {mt.transaction_number}"),
        ("4003", 0.0, chg, f"MT Commission {mt.transaction_number}"),
    ]
    return post_journal_voucher(
        session, mt.date, "MoneyTransfer", f"Money Transfer {mt.transaction_number}",
        lines, ref_type="money_transfer", ref_id=mt.id, created_by=created_by
    )


def post_existing_stock_voucher(session, es: ExistingStockMaster, created_by: str = "system"):
    val = round(float(getattr(es, "total_value", 0.0) or 0.0), 2)
    if val <= 0:
        return None
    eno = getattr(es, "entry_number", f"STK-{es.id}")
    lines = [
        ("1200", val, 0.0, f"Opening Stock Upload {eno}"),
        ("3001", 0.0, val, f"Opening Inventory Capital {eno}"),
    ]
    return post_journal_voucher(
        session, es.date, "Journal", f"Opening Stock {eno}",
        lines, ref_type="existing_stock", ref_id=es.id, created_by=created_by
    )


def post_bank_opening_voucher(session, bank: BankAccount, amount: float, tx_date=None, created_by: str = "system"):
    amt = round(float(amount or 0.0), 2)
    if abs(amt) < 0.01:
        return None
    dt = tx_date or datetime.date.today()
    if amt > 0:
        lines = [
            ("1002", amt, 0.0, f"Opening Bank Balance {bank.bank_name}"),
            ("3001", 0.0, amt, f"Opening Capital ({bank.bank_name})"),
        ]
    else:
        lines = [
            ("3001", abs(amt), 0.0, f"Opening Overdraft ({bank.bank_name})"),
            ("1002", 0.0, abs(amt), f"Opening Bank Balance {bank.bank_name}"),
        ]
    return post_journal_voucher(
        session, dt, "Journal", f"Bank Opening Balance: {bank.bank_name}",
        lines, ref_type="bank_opening", ref_id=bank.id, created_by=created_by
    )


def post_payment_voucher(session, pay: Payment, created_by: str = "system"):
    amt = float(pay.amount or 0.0)
    if amt <= 0:
        return None
    mode_acct = _cash_or_bank_account_code(pay.payment_mode)
    if pay.party_type == 'customer':
        vtype = "Receipt"
        lines = [
            (mode_acct, amt, 0.0, pay.remarks or "Customer Receipt"),
            ("1100", 0.0, amt, pay.remarks or "Customer Receipt"),
        ]
    else:
        vtype = "Payment"
        lines = [
            ("2001", amt, 0.0, pay.remarks or "Supplier Payment"),
            (mode_acct, 0.0, amt, pay.remarks or "Supplier Payment"),
        ]
    return post_journal_voucher(
        session, pay.date, vtype, pay.remarks or f"{vtype} #{pay.id}",
        lines, ref_type="payment", ref_id=pay.id, created_by=created_by
    )


def post_expense_voucher(session, exp: Expense, created_by: str = "system"):
    amt = float(exp.amount or 0.0)
    if amt <= 0:
        return None
    lines = [
        ("5100", amt, 0.0, exp.description or exp.voucher_number),
        (_cash_or_bank_account_code(exp.payment_mode), 0.0, amt, exp.voucher_number),
    ]
    return post_journal_voucher(
        session, exp.date, "Expense", f"Expense {exp.voucher_number}",
        lines, ref_type="expense", ref_id=exp.id, created_by=created_by
    )


def post_salary_voucher(session, sal: StaffSalaryPayment, created_by: str = "system"):
    amt = float(sal.net_paid or 0.0)
    if amt <= 0:
        return None
    lines = [
        ("5200", amt, 0.0, f"Salary {sal.payment_number}"),
        (_cash_or_bank_account_code(sal.payment_mode), 0.0, amt, sal.payment_number),
    ]
    return post_journal_voucher(
        session, sal.date, "Salary", f"Salary {sal.payment_number}",
        lines, ref_type="salary", ref_id=sal.id, created_by=created_by
    )


def post_stock_adjustment_voucher(session, adj: StockAdjustment, created_by: str = "system"):
    delta = round(float(adj.total_value_delta or 0.0), 2)
    if abs(delta) < 0.01:
        return None
    if delta < 0:
        lines = [
            ("5300", abs(delta), 0.0, f"Stock Shrinkage ({adj.reason})"),
            ("1200", 0.0, abs(delta), f"Inventory Adj {adj.adjustment_number}"),
        ]
    else:
        lines = [
            ("1200", delta, 0.0, f"Inventory Found/Surplus ({adj.reason})"),
            ("5300", 0.0, delta, f"Stock Adjustment {adj.adjustment_number}"),
        ]
    return post_journal_voucher(
        session, adj.date, "StockAdj", f"Stock Audit {adj.adjustment_number} - {adj.reason}",
        lines, ref_type="stock_adjustment", ref_id=adj.id, created_by=created_by
    )


def sync_missing_journal_vouchers(session, force_rebuild: bool = False) -> int:
    """Idempotently backfill operational rows missing JournalEntry records. Returns count created."""
    ensure_default_accounts(session)
    created_count = 0

    v2_row = session.query(Setting).filter_by(key='gl_perpetual_v2').first()
    if force_rebuild or not v2_row or v2_row.value != 'true':
        auto_refs = (
            'sale', 'sales_return', 'purchase', 'purchase_return', 'service',
            'payment', 'expense', 'salary', 'stock_adjustment', 'fund_transfer',
            'direct_tx', 'money_transfer', 'existing_stock', 'bank_opening'
        )
        old_jvs = session.query(JournalEntry).filter(JournalEntry.ref_type.in_(auto_refs)).all()
        for jv in old_jvs:
            session.delete(jv)
        session.flush()
        if not v2_row:
            session.add(Setting(key='gl_perpetual_v2', value='true'))
        else:
            v2_row.value = 'true'

    existing_refs = {
        (e.ref_type, e.ref_id)
        for e in session.query(JournalEntry.ref_type, JournalEntry.ref_id).filter(JournalEntry.ref_id != None).all()
    }

    for s in session.query(SalesMaster).all():
        if ('sale', s.id) not in existing_refs:
            has_bank = session.query(BankTransaction).filter_by(source_type='sale', source_id=s.id).first() is not None
            if post_sale_voucher(session, s, pay_mode="Bank" if has_bank else "Cash", created_by="sync"):
                created_count += 1

    for sr in session.query(SalesReturnMaster).all():
        if ('sales_return', sr.id) not in existing_refs:
            has_bank = session.query(BankTransaction).filter_by(source_type='sales_return', source_id=sr.id).first() is not None
            if post_sales_return_voucher(session, sr, pay_mode="Bank" if has_bank else "Cash", created_by="sync"):
                created_count += 1

    for p in session.query(PurchaseMaster).all():
        if ('purchase', p.id) not in existing_refs:
            has_bank = session.query(BankTransaction).filter_by(source_type='purchase', source_id=p.id).first() is not None
            if post_purchase_voucher(session, p, pay_mode="Bank" if has_bank else "Cash", created_by="sync"):
                created_count += 1

    for pr in session.query(PurchaseReturnMaster).all():
        if ('purchase_return', pr.id) not in existing_refs:
            has_bank = session.query(BankTransaction).filter_by(source_type='purchase_return', source_id=pr.id).first() is not None
            if post_purchase_return_voucher(session, pr, pay_mode="Bank" if has_bank else "Cash", created_by="sync"):
                created_count += 1

    for job in session.query(ServiceJob).filter(ServiceJob.total_amount > 0).all():
        if ('service', job.id) not in existing_refs:
            if post_service_voucher(session, job, created_by="sync"):
                created_count += 1

    for pay in session.query(Payment).all():
        if ('payment', pay.id) not in existing_refs:
            if post_payment_voucher(session, pay, created_by="sync"):
                created_count += 1

    for exp in session.query(Expense).all():
        if ('expense', exp.id) not in existing_refs:
            if post_expense_voucher(session, exp, created_by="sync"):
                created_count += 1

    for sal in session.query(StaffSalaryPayment).all():
        if ('salary', sal.id) not in existing_refs:
            if post_salary_voucher(session, sal, created_by="sync"):
                created_count += 1

    for adj in session.query(StockAdjustment).all():
        if ('stock_adjustment', adj.id) not in existing_refs:
            if post_stock_adjustment_voucher(session, adj, created_by="sync"):
                created_count += 1

    for ft in session.query(FundTransfer).all():
        if ('fund_transfer', ft.id) not in existing_refs:
            if post_fund_transfer_voucher(session, ft, created_by="sync"):
                created_count += 1

    for dt in session.query(DirectTransaction).all():
        if ('direct_tx', dt.id) not in existing_refs:
            if post_direct_transaction_voucher(session, dt, created_by="sync"):
                created_count += 1

    for mt in session.query(MoneyTransfer).all():
        if ('money_transfer', mt.id) not in existing_refs:
            if post_money_transfer_voucher(session, mt, created_by="sync"):
                created_count += 1

    for es in session.query(ExistingStockMaster).all():
        if ('existing_stock', es.id) not in existing_refs:
            if post_existing_stock_voucher(session, es, created_by="sync"):
                created_count += 1

    for bk in session.query(BankAccount).all():
        if ('bank_opening', bk.id) not in existing_refs:
            op_tx = session.query(BankTransaction).filter(
                BankTransaction.account_id == bk.id,
                BankTransaction.description.ilike('%Opening Balance%')
            ).first()
            if op_tx and float(op_tx.amount or 0.0) != 0:
                if post_bank_opening_voucher(session, bk, op_tx.amount, tx_date=op_tx.date, created_by="sync"):
                    created_count += 1

    session.commit()
    return created_count


def compute_trial_balance(session, from_date=None, to_date=None):
    """Compute Trial Balance rows & totals from Chart of Accounts + JournalLines."""
    sync_missing_journal_vouchers(session)
    accounts = session.query(Account).filter_by(is_active=True).order_by(Account.code).all()
    rows = []
    tot_open_dr = 0.0
    tot_open_cr = 0.0
    tot_per_dr = 0.0
    tot_per_cr = 0.0
    tot_close_dr = 0.0
    tot_close_cr = 0.0

    for acct in accounts:
        op_bal = float(acct.opening_balance or 0.0)
        is_dr_normal = acct.account_type in ("Asset", "Expense")
        op_dr = op_bal if (is_dr_normal and op_bal >= 0) or (not is_dr_normal and op_bal < 0) else 0.0
        op_cr = abs(op_bal) if op_dr == 0.0 and abs(op_bal) > 0 else 0.0

        q = session.query(JournalLine).join(JournalEntry).filter(JournalLine.account_id == acct.id)
        if from_date:
            before_lines = q.filter(JournalEntry.date < from_date).all()
            for l in before_lines:
                op_dr += float(l.debit or 0.0)
                op_cr += float(l.credit or 0.0)

        p_q = q
        if from_date:
            p_q = p_q.filter(JournalEntry.date >= from_date)
        if to_date:
            p_q = p_q.filter(JournalEntry.date <= to_date)
        period_lines = p_q.all()
        per_dr = sum(float(l.debit or 0.0) for l in period_lines)
        per_cr = sum(float(l.credit or 0.0) for l in period_lines)

        net = (op_dr + per_dr) - (op_cr + per_cr)
        close_dr = round(net, 2) if net > 0.001 else 0.0
        close_cr = round(abs(net), 2) if net < -0.001 else 0.0

        if abs(op_dr) > 0.001 or abs(op_cr) > 0.001 or abs(per_dr) > 0.001 or abs(per_cr) > 0.001:
            rows.append({
                "code": acct.code,
                "name": acct.name,
                "account_type": acct.account_type,
                "opening_dr": round(op_dr, 2),
                "opening_cr": round(op_cr, 2),
                "period_dr": round(per_dr, 2),
                "period_cr": round(per_cr, 2),
                "closing_dr": close_dr,
                "closing_cr": close_cr,
            })
            tot_open_dr = round(tot_open_dr + op_dr, 2)
            tot_open_cr = round(tot_open_cr + op_cr, 2)
            tot_per_dr = round(tot_per_dr + per_dr, 2)
            tot_per_cr = round(tot_per_cr + per_cr, 2)
            tot_close_dr = round(tot_close_dr + close_dr, 2)
            tot_close_cr = round(tot_close_cr + close_cr, 2)

    return {
        "rows": rows,
        "total_opening_dr": tot_open_dr,
        "total_opening_cr": tot_open_cr,
        "total_period_dr": tot_per_dr,
        "total_period_cr": tot_per_cr,
        "total_closing_dr": tot_close_dr,
        "total_closing_cr": tot_close_cr,
        "is_balanced": abs(tot_close_dr - tot_close_cr) <= 0.05,
    }


def compute_profit_and_loss(session, from_date=None, to_date=None):
    """Compute Trading & Profit and Loss statement across operational + GL COGS records."""
    sync_missing_journal_vouchers(session)

    def _filter_dt(q, col):
        if from_date:
            q = q.filter(col >= from_date)
        if to_date:
            q = q.filter(col <= to_date)
        return q

    sales = _filter_dt(session.query(SalesMaster), SalesMaster.date).all()
    gross_sales = sum(
        float(s.taxable_amount or 0.0) if (getattr(s, 'gst_enabled', False) and (s.taxable_amount or 0) > 0)
        else float(s.total_amount or 0.0)
        for s in sales
    )

    s_returns = _filter_dt(session.query(SalesReturnMaster), SalesReturnMaster.date).all()
    sales_returns = sum(
        float(sr.taxable_amount or 0.0) if (getattr(sr, 'gst_enabled', False) and (sr.taxable_amount or 0) > 0)
        else float(sr.total_amount or 0.0)
        for sr in s_returns
    )

    jobs_q = session.query(ServiceJob).filter(ServiceJob.total_amount > 0)
    if from_date:
        jobs_q = jobs_q.filter(ServiceJob.created_at >= datetime.datetime.combine(from_date, datetime.time.min))
    if to_date:
        jobs_q = jobs_q.filter(ServiceJob.created_at <= datetime.datetime.combine(to_date, datetime.time.max))
    service_income = sum(
        float(j.taxable_amount or 0.0) if (getattr(j, 'gst_enabled', False) and (j.taxable_amount or 0) > 0)
        else float(j.total_amount or 0.0)
        for j in jobs_q.all()
    )

    mt_rows = _filter_dt(session.query(MoneyTransfer), MoneyTransfer.date).all()
    mt_income = sum(float(mt.service_charge or 0.0) for mt in mt_rows)

    purchases = _filter_dt(session.query(PurchaseMaster), PurchaseMaster.date).all()
    gross_purchases = sum(
        float(p.taxable_amount or 0.0) if (getattr(p, 'gst_enabled', False) and (p.taxable_amount or 0) > 0)
        else float(p.total_amount or 0.0)
        for p in purchases
    )
    p_returns = _filter_dt(session.query(PurchaseReturnMaster), PurchaseReturnMaster.date).all()
    purchase_returns = sum(
        float(pr.taxable_amount or 0.0) if (getattr(pr, 'gst_enabled', False) and (pr.taxable_amount or 0) > 0)
        else float(pr.total_amount or 0.0)
        for pr in p_returns
    )

    cogs_acct = session.query(Account).filter_by(code="5001").first()
    cogs = 0.0
    if cogs_acct:
        cq = session.query(JournalLine).join(JournalEntry).filter(
            JournalLine.account_id == cogs_acct.id,
            JournalEntry.voucher_type != "Closing",
        )
        if from_date:
            cq = cq.filter(JournalEntry.date >= from_date)
        if to_date:
            cq = cq.filter(JournalEntry.date <= to_date)
        for ln in cq.all():
            cogs += float(ln.debit or 0.0) - float(ln.credit or 0.0)
    cogs = round(max(0.0, cogs), 2)

    other_gl_income = 0.0
    other_accts = session.query(Account).filter(Account.code == "4003").all()
    for ac in other_accts:
        jq = session.query(JournalLine).join(JournalEntry).filter(
            JournalLine.account_id == ac.id,
            JournalEntry.voucher_type == "Journal",
        )
        if from_date:
            jq = jq.filter(JournalEntry.date >= from_date)
        if to_date:
            jq = jq.filter(JournalEntry.date <= to_date)
        for ln in jq.all():
            other_gl_income += float(ln.credit or 0.0) - float(ln.debit or 0.0)

    operating_expenses = sum(float(e.amount or 0.0) for e in _filter_dt(session.query(Expense), Expense.date).all())
    salary_expenses = sum(float(s.net_paid or 0.0) for s in _filter_dt(session.query(StaffSalaryPayment), StaffSalaryPayment.date).all())
    adjs = _filter_dt(session.query(StockAdjustment), StockAdjustment.date).all()
    stock_shrinkage = sum(-float(a.total_value_delta or 0.0) for a in adjs)

    closing_inventory = round(sum(
        max(0.0, float(p.stock_qty or 0.0)) * float(p.purchase_price or 0.0)
        for p in session.query(Product).all()
    ), 2)

    net_sales = max(0.0, gross_sales - sales_returns)
    net_purchases = max(0.0, gross_purchases - purchase_returns)
    other_income = round(mt_income + other_gl_income, 2)
    total_revenue = round(net_sales + service_income + other_income, 2)
    gross_profit = round(total_revenue - cogs, 2)
    total_indirect_exp = round(operating_expenses + salary_expenses + stock_shrinkage, 2)
    net_profit = round(gross_profit - total_indirect_exp, 2)

    return {
        "gross_sales": round(gross_sales, 2),
        "sales_returns": round(sales_returns, 2),
        "net_sales": round(net_sales, 2),
        "service_income": round(service_income, 2),
        "other_income": other_income,
        "total_revenue": total_revenue,
        "gross_purchases": round(gross_purchases, 2),
        "purchase_returns": round(purchase_returns, 2),
        "net_purchases": round(net_purchases, 2),
        "cogs": cogs,
        "closing_inventory": closing_inventory,
        "gross_profit": gross_profit,
        "operating_expenses": round(operating_expenses, 2),
        "salary_expenses": round(salary_expenses, 2),
        "stock_shrinkage": round(stock_shrinkage, 2),
        "total_expenses": total_indirect_exp,
        "total_indirect_exp": total_indirect_exp,
        "net_profit": net_profit,
    }


def compute_balance_sheet(session, as_of_date=None):
    """Compute reconciled Balance Sheet directly from GL balances as of `as_of_date`."""
    tb = compute_trial_balance(session, to_date=as_of_date)
    by_code = {r["code"]: r for r in tb["rows"]}

    def _asset_bal(code):
        r = by_code.get(code)
        return round((r["closing_dr"] - r["closing_cr"]), 2) if r else 0.0

    def _liab_bal(code):
        r = by_code.get(code)
        return round((r["closing_cr"] - r["closing_dr"]), 2) if r else 0.0

    cash_balance = _asset_bal("1001")
    bank_balance = _asset_bal("1002")
    ar_net = _asset_bal("1100")
    receivables = round(max(0.0, ar_net), 2)
    customer_advances = round(max(0.0, -ar_net), 2)

    inventory_value = _asset_bal("1200")
    input_itc_bal = _asset_bal("1300")
    output_gst_bal = _liab_bal("2100")
    net_gst_payable = round(max(0.0, output_gst_bal - input_itc_bal), 2)
    net_gst_itc_asset = round(max(0.0, input_itc_bal - output_gst_bal), 2)

    ap_net = _liab_bal("2001")
    payables = round(max(0.0, ap_net), 2)
    supplier_advances = round(max(0.0, -ap_net), 2)

    capital = _liab_bal("3001")
    pl = compute_profit_and_loss(session, to_date=as_of_date)
    net_profit = round(pl["net_profit"], 2)

    gl_net_income = round(
        sum(
            (r["closing_cr"] - r["closing_dr"]) if r["account_type"] == "Revenue"
            else -(r["closing_dr"] - r["closing_cr"])
            for r in tb["rows"] if r["account_type"] in ("Revenue", "Expense")
        ),
        2,
    )

    total_assets = round(
        cash_balance + bank_balance + receivables + supplier_advances + inventory_value + net_gst_itc_asset,
        2,
    )
    total_liabilities = round(payables + customer_advances + net_gst_payable, 2)
    equity_and_reserves = round(capital + gl_net_income, 2)
    difference = round(total_assets - (total_liabilities + equity_and_reserves), 2)

    return {
        "cash_balance": cash_balance,
        "bank_balance": bank_balance,
        "receivables": receivables,
        "supplier_advances": supplier_advances,
        "inventory_value": inventory_value,
        "gst_itc_asset": net_gst_itc_asset,
        "total_assets": total_assets,
        "payables": payables,
        "customer_advances": customer_advances,
        "gst_payable": net_gst_payable,
        "total_liabilities": total_liabilities,
        "capital": capital,
        "net_profit": net_profit,
        "retained_earnings": gl_net_income,
        "equity_and_reserves": equity_and_reserves,
        "difference": difference,
        "is_balanced": abs(difference) <= 0.1,
    }


def compute_cash_flow_statement(session, from_date=None, to_date=None):
    """Compute Direct Cash Flow Statement across Cash & Bank accounts."""
    def _filter_dt(q, col):
        if from_date:
            q = q.filter(col >= from_date)
        if to_date:
            q = q.filter(col <= to_date)
        return q

    cash_in_rows = _filter_dt(session.query(CashTransaction), CashTransaction.date).all()
    bank_rows = _filter_dt(session.query(BankTransaction), BankTransaction.date).all()

    op_inflow = 0.0
    op_outflow = 0.0
    fin_inflow = 0.0
    fin_outflow = 0.0
    transfers_count = 0

    for c in cash_in_rows:
        st = (c.source_type or "").lower()
        amt = float(c.amount or 0.0)
        if st == "transfer":
            transfers_count += 1
            continue
        if st == "direct":
            if c.transaction_type == "in":
                fin_inflow += amt
            else:
                fin_outflow += amt
        else:
            if c.transaction_type == "in":
                op_inflow += amt
            else:
                op_outflow += amt

    for b in bank_rows:
        st = (b.source_type or "").lower()
        amt = float(b.amount or 0.0)
        if st == "transfer":
            transfers_count += 1
            continue
        desc_l = (b.description or "").lower()
        if st == "direct" or "opening balance" in desc_l:
            if b.transaction_type == "deposit":
                fin_inflow += amt
            else:
                fin_outflow += amt
        else:
            if b.transaction_type == "deposit":
                op_inflow += amt
            else:
                op_outflow += amt

    opening_cash_bank = 0.0
    if from_date:
        for c in session.query(CashTransaction).filter(CashTransaction.date < from_date).all():
            opening_cash_bank += float(c.amount or 0.0) if c.transaction_type == "in" else -float(c.amount or 0.0)
        for b in session.query(BankTransaction).filter(BankTransaction.date < from_date).all():
            opening_cash_bank += float(b.amount or 0.0) if b.transaction_type == "deposit" else -float(b.amount or 0.0)
    opening_cash_bank = round(opening_cash_bank, 2)

    net_operating = round(op_inflow - op_outflow, 2)
    net_financing = round(fin_inflow - fin_outflow, 2)
    net_change = round(net_operating + net_financing, 2)
    closing_cash_bank = round(opening_cash_bank + net_change, 2)
    return {
        "opening_cash_bank": opening_cash_bank,
        "operating_inflow": round(op_inflow, 2),
        "operating_outflow": round(op_outflow, 2),
        "net_operating": net_operating,
        "financing_inflow": round(fin_inflow, 2),
        "financing_outflow": round(fin_outflow, 2),
        "net_financing": net_financing,
        "net_change": net_change,
        "net_cash_change": net_change,
        "closing_cash_bank": closing_cash_bank,
        "contra_transfers_excluded": transfers_count,
    }


def compute_day_book(session, from_date=None, to_date=None, voucher_type=None):
    """Return chronological Day Book of Journal Entries with Dr/Cr totals."""
    from sqlalchemy import func
    sync_missing_journal_vouchers(session)
    q = session.query(JournalEntry)
    if from_date:
        q = q.filter(JournalEntry.date >= from_date)
    if to_date:
        q = q.filter(JournalEntry.date <= to_date)
    if voucher_type and voucher_type != "All":
        q = q.filter(func.lower(JournalEntry.voucher_type) == voucher_type.lower())
    entries = q.order_by(JournalEntry.date.asc(), JournalEntry.id.asc()).all()
    rows = []
    tot_dr = 0.0
    tot_cr = 0.0
    for jv in entries:
        dr = sum(float(l.debit or 0.0) for l in jv.lines)
        cr = sum(float(l.credit or 0.0) for l in jv.lines)
        acct_names = ", ".join(sorted({l.account.name for l in jv.lines if l.account}))
        rows.append({
            "id": jv.id,
            "date": jv.date,
            "voucher_no": jv.entry_number,
            "voucher_number": jv.entry_number,
            "voucher_type": jv.voucher_type,
            "accounts": acct_names,
            "narration": jv.narration or "",
            "debit": round(dr, 2),
            "credit": round(cr, 2),
            "total_debit": round(dr, 2),
            "total_credit": round(cr, 2),
        })
        tot_dr += dr
        tot_cr += cr
    return {"rows": rows, "total_debit": round(tot_dr, 2), "total_credit": round(tot_cr, 2)}


def compute_account_ledger(session, account_code: str, from_date=None, to_date=None):
    """Return detailed General Ledger statement with running balance for a specific Account."""
    sync_missing_journal_vouchers(session)
    acct = session.query(Account).filter_by(code=account_code).first()
    if not acct:
        return {"account": None, "opening_balance": 0.0, "rows": [], "closing_balance": 0.0}

    is_dr_normal = acct.account_type in ("Asset", "Expense")
    op_bal = float(acct.opening_balance or 0.0)
    signed_op = op_bal if is_dr_normal else -op_bal

    q = session.query(JournalLine).join(JournalEntry).filter(JournalLine.account_id == acct.id)
    if from_date:
        for ln in q.filter(JournalEntry.date < from_date).all():
            signed_op += float(ln.debit or 0.0) - float(ln.credit or 0.0)
        q = q.filter(JournalEntry.date >= from_date)
    if to_date:
        q = q.filter(JournalEntry.date <= to_date)

    lines = q.order_by(JournalEntry.date.asc(), JournalEntry.id.asc(), JournalLine.id.asc()).all()
    running = signed_op
    rows = []
    for ln in lines:
        dr = float(ln.debit or 0.0)
        cr = float(ln.credit or 0.0)
        running += dr - cr
        disp_bal = running if is_dr_normal else -running
        rows.append({
            "date": ln.entry.date,
            "voucher_no": ln.entry.entry_number,
            "voucher_number": ln.entry.entry_number,
            "voucher_type": ln.entry.voucher_type,
            "narration": ln.line_note or ln.entry.narration or "",
            "debit": round(dr, 2),
            "credit": round(cr, 2),
            "balance": round(disp_bal, 2),
            "side": "Dr" if running >= 0 else "Cr",
            "balance_side": "Dr" if running >= 0 else "Cr",
        })
    closing_disp = running if is_dr_normal else -running
    return {
        "account": f"{acct.code} - {acct.name} ({acct.account_type})",
        "opening_balance": round(signed_op if is_dr_normal else -signed_op, 2),
        "rows": rows,
        "closing_balance": round(closing_disp, 2),
    }


def close_financial_year(session, close_date: datetime.date, created_by: str = "admin"):
    """Post FY Closing Entry transferring Revenue & Expense balances to Owner's Equity (3001)."""
    sync_missing_journal_vouchers(session)
    existing = session.query(JournalEntry).filter_by(voucher_type="Closing", date=close_date).first()
    if existing:
        return False, f"Financial Year closing voucher already exists for {close_date} ({existing.entry_number})."

    tb = compute_trial_balance(session, to_date=close_date)
    lines = []
    net_transfer = 0.0
    for r in tb["rows"]:
        if r["account_type"] == "Revenue":
            bal = round(r["closing_cr"] - r["closing_dr"], 2)
            if abs(bal) > 0.01:
                if bal > 0:
                    lines.append((r["code"], bal, 0.0, f"FY Close {r['name']}"))
                else:
                    lines.append((r["code"], 0.0, abs(bal), f"FY Close {r['name']}"))
                net_transfer += bal
        elif r["account_type"] == "Expense":
            bal = round(r["closing_dr"] - r["closing_cr"], 2)
            if abs(bal) > 0.01:
                if bal > 0:
                    lines.append((r["code"], 0.0, bal, f"FY Close {r['name']}"))
                else:
                    lines.append((r["code"], abs(bal), 0.0, f"FY Close {r['name']}"))
                net_transfer -= bal

    net_transfer = round(net_transfer, 2)
    if not lines:
        return False, "No Revenue or Expense balances found to close."
    if net_transfer >= 0:
        lines.append(("3001", 0.0, net_transfer, f"Net Profit Transferred for FY Ending {close_date}"))
    else:
        lines.append(("3001", abs(net_transfer), 0.0, f"Net Loss Transferred for FY Ending {close_date}"))

    jv = post_journal_voucher(
        session, close_date, "Closing", f"Financial Year Closing Entry ({close_date})",
        lines, ref_type="fy_close", ref_id=int(close_date.strftime("%Y%m%d")), created_by=created_by
    )
    lock_row = session.query(Setting).filter_by(key='accounting_lock_date').first()
    if not lock_row:
        session.add(Setting(key='accounting_lock_date', value=close_date.strftime("%Y-%m-%d")))
    else:
        lock_row.value = close_date.strftime("%Y-%m-%d")
    session.commit()
    return True, f"Financial Year closed cleanly ({jv.entry_number}). Period locked up to {close_date}."


def compute_aging_report(session, party_type: str = "customer", as_of_date=None):
    """Compute overdue ageing buckets (0-30, 31-60, 61-90, 90+ days) from open invoices/bills."""
    ref_date = as_of_date or datetime.date.today()
    buckets_by_party = {}

    if party_type == "customer":
        parties = {c.id: c for c in session.query(Customer).all()}
        docs = session.query(SalesMaster).filter(SalesMaster.balance_receivable > 0.001).all()
        for d in docs:
            p = parties.get(d.customer_id)
            if not p:
                continue
            entry = buckets_by_party.setdefault(p.id, {
                "name": p.name, "mobile": p.mobile, "0_30": 0.0, "31_60": 0.0, "61_90": 0.0, "90_plus": 0.0, "total": 0.0
            })
            age = max(0, (ref_date - (d.date or ref_date)).days)
            amt = float(d.balance_receivable or 0.0)
            if age <= 30:
                entry["0_30"] += amt
            elif age <= 60:
                entry["31_60"] += amt
            elif age <= 90:
                entry["61_90"] += amt
            else:
                entry["90_plus"] += amt
            entry["total"] += amt
    else:
        parties = {s.id: s for s in session.query(Supplier).all()}
        docs = session.query(PurchaseMaster).filter(PurchaseMaster.balance_payable > 0.001).all()
        for d in docs:
            p = parties.get(d.supplier_id)
            if not p:
                continue
            entry = buckets_by_party.setdefault(p.id, {
                "name": p.name, "mobile": p.mobile, "0_30": 0.0, "31_60": 0.0, "61_90": 0.0, "90_plus": 0.0, "total": 0.0
            })
            age = max(0, (ref_date - (d.date or ref_date)).days)
            amt = float(d.balance_payable or 0.0)
            if age <= 30:
                entry["0_30"] += amt
            elif age <= 60:
                entry["31_60"] += amt
            elif age <= 90:
                entry["61_90"] += amt
            else:
                entry["90_plus"] += amt
            entry["total"] += amt

    rows = sorted(buckets_by_party.values(), key=lambda r: r["total"], reverse=True)
    for r in rows:
        for k in ("0_30", "31_60", "61_90", "90_plus", "total"):
            r[k] = round(r[k], 2)
    return rows
