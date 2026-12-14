import datetime
from models import (
    Account, JournalEntry, JournalLine, BankAccount, CashTransaction, BankTransaction,
    SalesMaster, SalesReturnMaster, PurchaseMaster, PurchaseReturnMaster,
    ServiceJob, Payment, Expense, StaffSalaryPayment, Product, Customer, Supplier,
    StockAdjustment, DirectTransaction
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
    ("5001", "Purchase / Cost of Goods", "Expense", "Direct Expenses"),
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
    paid = float(sale.paid_amount or 0.0)
    bal = float(sale.balance_receivable or 0.0)
    tax_amt = float(getattr(sale, 'total_gst', 0.0) or 0.0) if getattr(sale, 'gst_enabled', False) else 0.0
    taxable = float(getattr(sale, 'taxable_amount', 0.0) or 0.0)
    if taxable <= 0:
        taxable = max(0.0, float(sale.total_amount or 0.0) - tax_amt)
    ro = float(getattr(sale, 'round_off', 0.0) or 0.0)

    lines = [
        (_cash_or_bank_account_code(pay_mode), paid, 0.0, f"Received for {sale.invoice_number}"),
        ("1100", bal, 0.0, f"Receivable {sale.invoice_number}"),
        ("4001", 0.0, taxable, f"Sales {sale.invoice_number}"),
        ("2100", 0.0, tax_amt, f"Output GST {sale.invoice_number}"),
    ]
    if ro > 0.001:
        lines.append(("5900", 0.0, ro, "Round Off"))
    elif ro < -0.001:
        lines.append(("5900", abs(ro), 0.0, "Round Off"))
    return post_journal_voucher(
        session, sale.date, "Sales", f"Sales Invoice {sale.invoice_number}",
        lines, ref_type="sale", ref_id=sale.id, created_by=created_by
    )


def post_sales_return_voucher(session, sr: SalesReturnMaster, pay_mode: str = "Cash", created_by: str = "system"):
    refund = float(sr.refund_amount or 0.0)
    adj = float(sr.balance_deducted or 0.0)
    tax_amt = float(getattr(sr, 'total_gst', 0.0) or 0.0)
    taxable = float(getattr(sr, 'taxable_amount', 0.0) or 0.0)
    if taxable <= 0:
        taxable = max(0.0, float(sr.total_amount or 0.0) - tax_amt)
    lines = [
        ("4001", taxable, 0.0, f"Sales Return {sr.return_number}"),
        ("2100", tax_amt, 0.0, f"GST Reversal {sr.return_number}"),
        (_cash_or_bank_account_code(pay_mode), 0.0, refund, f"Refund {sr.return_number}"),
        ("1100", 0.0, adj, f"Credit Adj {sr.return_number}"),
    ]
    return post_journal_voucher(
        session, sr.date, "CreditNote", f"Sales Return {sr.return_number}",
        lines, ref_type="sales_return", ref_id=sr.id, created_by=created_by
    )


def post_purchase_voucher(session, pur: PurchaseMaster, pay_mode: str = "Cash", created_by: str = "system"):
    paid = float(pur.paid_amount or 0.0)
    bal = float(pur.balance_payable or 0.0)
    tax_amt = float(getattr(pur, 'total_gst', 0.0) or 0.0) if getattr(pur, 'gst_enabled', False) else 0.0
    taxable = float(getattr(pur, 'taxable_amount', 0.0) or 0.0)
    if taxable <= 0:
        taxable = max(0.0, float(pur.total_amount or 0.0) - tax_amt)
    ro = float(getattr(pur, 'round_off', 0.0) or 0.0)

    lines = [
        ("5001", taxable, 0.0, f"Purchase {pur.invoice_number}"),
        ("1300", tax_amt, 0.0, f"Input ITC {pur.invoice_number}"),
        (_cash_or_bank_account_code(pay_mode), 0.0, paid, f"Paid for {pur.invoice_number}"),
        ("2001", 0.0, bal, f"Payable {pur.invoice_number}"),
    ]
    if ro > 0.001:
        lines.append(("5900", ro, 0.0, "Round Off"))
    elif ro < -0.001:
        lines.append(("5900", 0.0, abs(ro), "Round Off"))
    return post_journal_voucher(
        session, pur.date, "Purchase", f"Purchase Bill {pur.invoice_number}",
        lines, ref_type="purchase", ref_id=pur.id, created_by=created_by
    )


def post_purchase_return_voucher(session, pr: PurchaseReturnMaster, pay_mode: str = "Cash", created_by: str = "system"):
    refund = float(pr.refund_received or 0.0)
    adj = float(pr.balance_deducted or 0.0)
    tax_amt = float(getattr(pr, 'total_gst', 0.0) or 0.0)
    taxable = float(getattr(pr, 'taxable_amount', 0.0) or 0.0)
    if taxable <= 0:
        taxable = max(0.0, float(pr.total_amount or 0.0) - tax_amt)
    lines = [
        (_cash_or_bank_account_code(pay_mode), refund, 0.0, f"Refund {pr.return_number}"),
        ("2001", adj, 0.0, f"Debit Adj {pr.return_number}"),
        ("5001", 0.0, taxable, f"Purchase Return {pr.return_number}"),
        ("1300", 0.0, tax_amt, f"ITC Reversal {pr.return_number}"),
    ]
    return post_journal_voucher(
        session, pr.date, "DebitNote", f"Purchase Return {pr.return_number}",
        lines, ref_type="purchase_return", ref_id=pr.id, created_by=created_by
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


def sync_missing_journal_vouchers(session):
    """Idempotently backfill historical operational rows missing JournalEntry records."""
    ensure_default_accounts(session)
    existing_refs = {(e.ref_type, e.ref_id) for e in session.query(JournalEntry.ref_type, JournalEntry.ref_id).filter(JournalEntry.ref_id != None).all()}

    for s in session.query(SalesMaster).all():
        if ('sale', s.id) not in existing_refs:
            has_bank = session.query(BankTransaction).filter_by(source_type='sale', source_id=s.id).first() is not None
            post_sale_voucher(session, s, pay_mode="Bank" if has_bank else "Cash", created_by="sync")

    for sr in session.query(SalesReturnMaster).all():
        if ('sales_return', sr.id) not in existing_refs:
            has_bank = session.query(BankTransaction).filter_by(source_type='sales_return', source_id=sr.id).first() is not None
            post_sales_return_voucher(session, sr, pay_mode="Bank" if has_bank else "Cash", created_by="sync")

    for p in session.query(PurchaseMaster).all():
        if ('purchase', p.id) not in existing_refs:
            has_bank = session.query(BankTransaction).filter_by(source_type='purchase', source_id=p.id).first() is not None
            post_purchase_voucher(session, p, pay_mode="Bank" if has_bank else "Cash", created_by="sync")

    for pr in session.query(PurchaseReturnMaster).all():
        if ('purchase_return', pr.id) not in existing_refs:
            has_bank = session.query(BankTransaction).filter_by(source_type='purchase_return', source_id=pr.id).first() is not None
            post_purchase_return_voucher(session, pr, pay_mode="Bank" if has_bank else "Cash", created_by="sync")

    for pay in session.query(Payment).all():
        if ('payment', pay.id) not in existing_refs and not pay.job_id:
            post_payment_voucher(session, pay, created_by="sync")

    for exp in session.query(Expense).all():
        if ('expense', exp.id) not in existing_refs:
            post_expense_voucher(session, exp, created_by="sync")

    for sal in session.query(StaffSalaryPayment).all():
        if ('salary', sal.id) not in existing_refs:
            post_salary_voucher(session, sal, created_by="sync")

    for adj in session.query(StockAdjustment).all():
        if ('stock_adjustment', adj.id) not in existing_refs:
            post_stock_adjustment_voucher(session, adj, created_by="sync")

    session.commit()


def compute_trial_balance(session, from_date=None, to_date=None):
    """Compute Trial Balance rows & totals from Chart of Accounts + JournalLines."""
    sync_missing_journal_vouchers(session)
    accounts = session.query(Account).filter_by(is_active=True).order_by(Account.code).all()
    rows = []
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
            tot_close_dr = round(tot_close_dr + close_dr, 2)
            tot_close_cr = round(tot_close_cr + close_cr, 2)

    return {
        "rows": rows,
        "total_closing_dr": tot_close_dr,
        "total_closing_cr": tot_close_cr,
        "is_balanced": abs(tot_close_dr - tot_close_cr) <= 0.05,
    }


def compute_profit_and_loss(session, from_date=None, to_date=None):
    """Compute Trading & Profit and Loss statement across operational + GL records."""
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

    jobs_q = session.query(ServiceJob)
    if from_date:
        jobs_q = jobs_q.filter(ServiceJob.created_at >= datetime.datetime.combine(from_date, datetime.time.min))
    if to_date:
        jobs_q = jobs_q.filter(ServiceJob.created_at <= datetime.datetime.combine(to_date, datetime.time.max))
    service_income = sum(
        float(j.taxable_amount or 0.0) if (getattr(j, 'gst_enabled', False) and (j.taxable_amount or 0) > 0)
        else float(j.total_amount or 0.0)
        for j in jobs_q.all()
    )

    direct_incomes = sum(
        float(d.amount or 0.0) for d in _filter_dt(
            session.query(DirectTransaction).filter_by(transaction_type='deposit'), DirectTransaction.date
        ).all()
    )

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

    operating_expenses = sum(float(e.amount or 0.0) for e in _filter_dt(session.query(Expense), Expense.date).all())
    salary_expenses = sum(float(s.net_paid or 0.0) for s in _filter_dt(session.query(StaffSalaryPayment), StaffSalaryPayment.date).all())
    adjs = _filter_dt(session.query(StockAdjustment), StockAdjustment.date).all()
    stock_shrinkage = sum(max(0.0, -float(a.total_value_delta or 0.0)) for a in adjs)

    net_sales = max(0.0, gross_sales - sales_returns)
    net_purchases = max(0.0, gross_purchases - purchase_returns)
    total_revenue = round(net_sales + service_income + direct_incomes, 2)
    gross_profit = round(total_revenue - net_purchases, 2)
    total_indirect_exp = round(operating_expenses + salary_expenses + stock_shrinkage, 2)
    net_profit = round(gross_profit - total_indirect_exp, 2)

    return {
        "gross_sales": round(gross_sales, 2),
        "sales_returns": round(sales_returns, 2),
        "net_sales": round(net_sales, 2),
        "service_income": round(service_income, 2),
        "other_income": round(direct_incomes, 2),
        "total_revenue": total_revenue,
        "gross_purchases": round(gross_purchases, 2),
        "purchase_returns": round(purchase_returns, 2),
        "net_purchases": round(net_purchases, 2),
        "gross_profit": gross_profit,
        "operating_expenses": round(operating_expenses, 2),
        "salary_expenses": round(salary_expenses, 2),
        "stock_shrinkage": round(stock_shrinkage, 2),
        "total_expenses": total_indirect_exp,
        "net_profit": net_profit,
    }


def compute_balance_sheet(session, as_of_date=None):
    """Compute Assets vs Liabilities + Equity Snapshot."""
    cash_in = sum(float(c.amount or 0.0) for c in session.query(CashTransaction).filter_by(transaction_type='in').all())
    cash_out = sum(float(c.amount or 0.0) for c in session.query(CashTransaction).filter_by(transaction_type='out').all())
    cash_balance = round(cash_in - cash_out, 2)

    bank_balance = round(sum(float(b.balance or 0.0) for b in session.query(BankAccount).all()), 2)
    receivables = round(sum(max(0.0, float(c.outstanding_balance or 0.0)) for c in session.query(Customer).all()), 2)
    payables = round(sum(max(0.0, float(s.outstanding_balance or 0.0)) for s in session.query(Supplier).all()), 2)

    inventory_value = round(sum(
        max(0.0, float(p.stock_qty or 0.0)) * float(p.purchase_price or 0.0)
        for p in session.query(Product).all()
    ), 2)

    output_gst = sum(float(s.total_gst or 0.0) for s in session.query(SalesMaster).filter_by(gst_enabled=True).all()) - \
                 sum(float(sr.total_gst or 0.0) for sr in session.query(SalesReturnMaster).filter_by(gst_enabled=True).all())
    input_gst = sum(float(p.total_gst or 0.0) for p in session.query(PurchaseMaster).filter_by(gst_enabled=True).all()) - \
                sum(float(pr.total_gst or 0.0) for pr in session.query(PurchaseReturnMaster).filter_by(gst_enabled=True).all())
    net_gst_payable = round(max(0.0, output_gst - input_gst), 2)
    net_gst_itc_asset = round(max(0.0, input_gst - output_gst), 2)

    pl = compute_profit_and_loss(session, to_date=as_of_date)
    total_assets = round(cash_balance + bank_balance + receivables + inventory_value + net_gst_itc_asset, 2)
    total_liabilities = round(payables + net_gst_payable, 2)
    owner_equity_and_reserves = round(total_assets - total_liabilities, 2)

    return {
        "cash_balance": cash_balance,
        "bank_balance": bank_balance,
        "receivables": receivables,
        "inventory_value": inventory_value,
        "gst_itc_asset": net_gst_itc_asset,
        "total_assets": total_assets,
        "payables": payables,
        "gst_payable": net_gst_payable,
        "total_liabilities": total_liabilities,
        "net_profit": pl["net_profit"],
        "equity_and_reserves": owner_equity_and_reserves,
    }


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
