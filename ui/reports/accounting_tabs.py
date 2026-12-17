"""Enterprise Accounting, GST Compliance (B2B/B2CL/B2CS/HSN/JSON/E-Way), Financial Statements, Ageing & Audit UI."""

import datetime
import json
import os
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QTabWidget, QDateEdit,
    QComboBox, QLineEdit, QDoubleSpinBox, QDialog, QFormLayout, QMessageBox,
    QFileDialog, QFrame, QSplitter, QAbstractItemView
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor, QFont
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from database import Session, validate_period_open, record_audit_log, get_current_user
from models import (
    Account, JournalEntry, JournalLine, AuditLog,
    SalesMaster, SalesReturnMaster, PurchaseMaster, PurchaseReturnMaster,
    Setting, Product, ServiceJob, Customer
)
from utils.accounting import (
    ensure_default_accounts, post_journal_voucher, sync_missing_journal_vouchers,
    compute_trial_balance, compute_profit_and_loss, compute_balance_sheet,
    compute_aging_report, compute_cash_flow_statement, compute_day_book,
    compute_account_ledger, close_financial_year
)
from utils.formatters import format_inr, calculate_gst_line, effective_sale_tax_mode
from utils.permissions import has_permission


def _style_exec_table(tbl):
    tbl.verticalHeader().setVisible(False)
    tbl.verticalHeader().setDefaultSectionSize(34)
    tbl.setAlternatingRowColors(True)
    tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
    tbl.setSelectionBehavior(QAbstractItemView.SelectRows)


def _right_item(text, bold=False, color=None):
    it = QTableWidgetItem(text)
    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    if color:
        it.setForeground(QColor(color))
    return it


def _get_shop_info(session):
    def _val(k, default=""):
        row = session.query(Setting).filter_by(key=k).first()
        return (row.value or default) if row else default

    return {
        "shop_name": _val("shop_name", "Shop"),
        "address": _val("shop_address", ""),
        "phone": _val("shop_contact", ""),
        "gstin": _val("shop_gst", ""),
        "state": _val("shop_state", ""),
    }


def _extract_state_code(gstin: str, fallback="33") -> str:
    s = (gstin or "").strip()
    if len(s) >= 2 and s[:2].isdigit():
        return s[:2]
    return fallback


def build_gst_compliance_data(session, from_dt, to_dt):
    """Aggregate GSTR-1/2 net of Credit/Debit Notes, B2B/B2CL/B2CS, HSN, GSTR-3B, GSTR-1 JSON, and E-Way JSON."""
    shop_info = _get_shop_info(session)
    supplier_gstin = (shop_info.get("gstin") or "").strip().upper()
    supp_pos = _extract_state_code(supplier_gstin, "33")

    sales = session.query(SalesMaster).options(
        joinedload(SalesMaster.customer), joinedload(SalesMaster.items)
    ).filter(
        SalesMaster.date >= from_dt,
        SalesMaster.date <= to_dt,
        SalesMaster.gst_enabled == True,
    ).order_by(SalesMaster.date.desc()).all()

    sales_returns = session.query(SalesReturnMaster).options(
        joinedload(SalesReturnMaster.customer), joinedload(SalesReturnMaster.items)
    ).filter(
        SalesReturnMaster.date >= from_dt,
        SalesReturnMaster.date <= to_dt,
        SalesReturnMaster.gst_enabled == True,
    ).order_by(SalesReturnMaster.date.desc()).all()

    purchases = session.query(PurchaseMaster).options(
        joinedload(PurchaseMaster.supplier), joinedload(PurchaseMaster.items)
    ).filter(
        PurchaseMaster.date >= from_dt,
        PurchaseMaster.date <= to_dt,
        PurchaseMaster.gst_enabled == True,
    ).order_by(PurchaseMaster.date.desc()).all()

    purchase_returns = session.query(PurchaseReturnMaster).options(
        joinedload(PurchaseReturnMaster.supplier), joinedload(PurchaseReturnMaster.items)
    ).filter(
        PurchaseReturnMaster.date >= from_dt,
        PurchaseReturnMaster.date <= to_dt,
        PurchaseReturnMaster.gst_enabled == True,
    ).order_by(PurchaseReturnMaster.date.desc()).all()

    slabs = [0.0, 5.0, 12.0, 18.0, 28.0]
    sales_slab = {r: {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total_gst": 0.0} for r in slabs}
    purch_slab = {r: {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total_gst": 0.0} for r in slabs}

    b2b_rows, b2cl_rows, cdnr_rows = [], [], []
    b2cs_map = {}
    hsn_map = {}
    b2b_inv_items = {}

    def _add_hsn(hsn, uqc, qty, taxable, igst, cgst, sgst, val, sign=1.0):
        key = ((hsn or "NA").strip() or "NA", (uqc or "NOS").strip().upper() or "NOS")
        entry = hsn_map.setdefault(key, {
            "HSN": key[0], "UQC": key[1], "Total Qty": 0.0,
            "Taxable Value": 0.0, "IGST": 0.0, "CGST": 0.0, "SGST": 0.0, "Total Value": 0.0
        })
        entry["Total Qty"] = round(entry["Total Qty"] + sign * float(qty or 0.0), 2)
        entry["Taxable Value"] = round(entry["Taxable Value"] + sign * float(taxable or 0.0), 2)
        entry["IGST"] = round(entry["IGST"] + sign * float(igst or 0.0), 2)
        entry["CGST"] = round(entry["CGST"] + sign * float(cgst or 0.0), 2)
        entry["SGST"] = round(entry["SGST"] + sign * float(sgst or 0.0), 2)
        entry["Total Value"] = round(entry["Total Value"] + sign * float(val or 0.0), 2)

    prod_hsn = {p.id: (p.hsn_code or "") for p in session.query(Product).all()}

    net_s_taxable = net_s_cgst = net_s_sgst = net_s_igst = net_s_gst = 0.0
    for s in sales:
        cust_gstin = (getattr(s.customer, "gst", "") or "").strip().upper() if s.customer else ""
        cust_name = s.customer.name if s.customer else "Walk-in"
        pos = _extract_state_code(cust_gstin, supp_pos)
        is_inter = (getattr(s, "gst_type", "CGST+SGST") or "CGST+SGST").upper() != "CGST+SGST"

        s_taxable = float(getattr(s, "taxable_amount", 0.0) or s.total_amount or 0.0)
        s_cgst = float(getattr(s, "total_cgst", 0.0) or 0.0)
        s_sgst = float(getattr(s, "total_sgst", 0.0) or 0.0)
        s_igst = float(getattr(s, "total_igst", 0.0) or 0.0)
        s_gst = float(getattr(s, "total_gst", 0.0) or 0.0)

        net_s_taxable += s_taxable
        net_s_cgst += s_cgst
        net_s_sgst += s_sgst
        net_s_igst += s_igst
        net_s_gst += s_gst

        row_base = {
            "Invoice No": s.invoice_number,
            "Date": s.date.strftime("%Y-%m-%d"),
            "Customer": cust_name,
            "GSTIN": cust_gstin,
            "POS": pos,
            "Supply Type": "Inter-State" if is_inter else "Intra-State",
            "Taxable Value": round(s_taxable, 2),
            "CGST": round(s_cgst, 2),
            "SGST": round(s_sgst, 2),
            "IGST": round(s_igst, 2),
            "Total GST": round(s_gst, 2),
            "Invoice Total": round(float(s.total_amount or 0.0), 2),
        }
        is_b2b = len(cust_gstin) == 15
        if is_b2b:
            b2b_rows.append(row_base)
            b2b_inv_items[s.invoice_number] = {}
        elif is_inter and float(s.total_amount or 0.0) > 250000.0:
            b2cl_rows.append(row_base)

        for it in (s.items or []):
            r_raw = float(getattr(it, "gst_rate", 0.0) or 0.0)
            r_match = min(slabs, key=lambda x: abs(x - r_raw))
            stored_tx = getattr(it, "taxable_value", None)
            if stored_tx is not None and stored_tx > 0:
                it_tx = float(stored_tx)
                it_gst = float(getattr(it, "tax_amount", 0.0) or 0.0)
                it_c = float(getattr(it, "cgst_amount", 0.0) or 0.0)
                it_s = float(getattr(it, "sgst_amount", 0.0) or 0.0)
                it_i = float(getattr(it, "igst_amount", 0.0) or 0.0)
            else:
                calc = calculate_gst_line(
                    it.rate, it.qty, r_raw, getattr(s, "gst_type", "CGST+SGST"),
                    gst_enabled=True, discount=getattr(it, "discount", 0.0) or 0.0,
                    tax_mode=effective_sale_tax_mode(s),
                )
                it_tx, it_gst, it_c, it_s, it_i = (
                    calc["taxable_value"], calc["tax_amount"], calc["cgst_amount"],
                    calc["sgst_amount"], calc["igst_amount"]
                )
            sales_slab[r_match]["taxable"] += it_tx
            sales_slab[r_match]["cgst"] += it_c
            sales_slab[r_match]["sgst"] += it_s
            sales_slab[r_match]["igst"] += it_i
            sales_slab[r_match]["total_gst"] += it_gst

            if is_b2b:
                bucket = b2b_inv_items[s.invoice_number].setdefault(r_match, {"txval": 0.0, "camt": 0.0, "samt": 0.0, "iamt": 0.0})
                bucket["txval"] = round(bucket["txval"] + it_tx, 2)
                bucket["camt"] = round(bucket["camt"] + it_c, 2)
                bucket["samt"] = round(bucket["samt"] + it_s, 2)
                bucket["iamt"] = round(bucket["iamt"] + it_i, 2)
            elif not (is_inter and float(s.total_amount or 0.0) > 250000.0):
                b2cs_key = ("OE", pos, "INTER" if is_inter else "INTRA", r_match)
                b2cs_e = b2cs_map.setdefault(b2cs_key, {
                    "Type": "OE", "POS": pos, "Supply Type": "Inter-State" if is_inter else "Intra-State",
                    "GST Rate": r_match, "Taxable Value": 0.0, "CGST": 0.0, "SGST": 0.0, "IGST": 0.0, "Total GST": 0.0
                })
                b2cs_e["Taxable Value"] = round(b2cs_e["Taxable Value"] + it_tx, 2)
                b2cs_e["CGST"] = round(b2cs_e["CGST"] + it_c, 2)
                b2cs_e["SGST"] = round(b2cs_e["SGST"] + it_s, 2)
                b2cs_e["IGST"] = round(b2cs_e["IGST"] + it_i, 2)
                b2cs_e["Total GST"] = round(b2cs_e["Total GST"] + it_gst, 2)

            hsn = getattr(it, "hsn_code", None) or prod_hsn.get(it.product_id, "")
            _add_hsn(hsn, getattr(it, "unit", "NOS"), it.qty, it_tx, it_i, it_c, it_s, it_tx + it_gst, sign=1.0)

        if not (s.items or []) and not is_b2b and not (is_inter and float(s.total_amount or 0.0) > 250000.0):
            b2cs_key = ("OE", pos, "INTER" if is_inter else "INTRA", 18.0)
            b2cs_e = b2cs_map.setdefault(b2cs_key, {
                "Type": "OE", "POS": pos, "Supply Type": "Inter-State" if is_inter else "Intra-State",
                "GST Rate": 18.0, "Taxable Value": 0.0, "CGST": 0.0, "SGST": 0.0, "IGST": 0.0, "Total GST": 0.0
            })
            b2cs_e["Taxable Value"] = round(b2cs_e["Taxable Value"] + s_taxable, 2)
            b2cs_e["CGST"] = round(b2cs_e["CGST"] + s_cgst, 2)
            b2cs_e["SGST"] = round(b2cs_e["SGST"] + s_sgst, 2)
            b2cs_e["IGST"] = round(b2cs_e["IGST"] + s_igst, 2)
            b2cs_e["Total GST"] = round(b2cs_e["Total GST"] + s_gst, 2)

    # Include GST-enabled Service & Repair Invoices in Outward Supplies (GSTR-1/3B/HSN)
    gst_services = session.query(ServiceJob).filter(
        ServiceJob.gst_enabled == True,
        func.date(ServiceJob.created_at) >= from_dt,
        func.date(ServiceJob.created_at) <= to_dt,
    ).all()
    for job in gst_services:
        j_gst = float(getattr(job, "total_gst", 0.0) or 0.0)
        j_tx = float(getattr(job, "taxable_amount", 0.0) or 0.0)
        if j_tx <= 0:
            j_tx = max(0.0, float(job.total_amount or 0.0) - j_gst)
        j_c = round(j_gst / 2.0, 2)
        j_s = round(j_gst - j_c, 2)
        r_raw = float(getattr(job, "gst_rate", 18.0) or 18.0)
        r_match = min(slabs, key=lambda x: abs(x - r_raw))
        net_s_taxable += j_tx
        net_s_cgst += j_c
        net_s_sgst += j_s
        net_s_gst += j_gst
        sales_slab[r_match]["taxable"] += j_tx
        sales_slab[r_match]["cgst"] += j_c
        sales_slab[r_match]["sgst"] += j_s
        sales_slab[r_match]["total_gst"] += j_gst
        b2cs_key = ("OE", supp_pos, "INTRA", r_match)
        b2cs_e = b2cs_map.setdefault(b2cs_key, {
            "Type": "OE", "POS": supp_pos, "Supply Type": "Intra-State",
            "GST Rate": r_match, "Taxable Value": 0.0, "CGST": 0.0, "SGST": 0.0, "IGST": 0.0, "Total GST": 0.0
        })
        b2cs_e["Taxable Value"] = round(b2cs_e["Taxable Value"] + j_tx, 2)
        b2cs_e["CGST"] = round(b2cs_e["CGST"] + j_c, 2)
        b2cs_e["SGST"] = round(b2cs_e["SGST"] + j_s, 2)
        b2cs_e["Total GST"] = round(b2cs_e["Total GST"] + j_gst, 2)
        sac = (getattr(job, "sac_code", None) or "998729").strip() or "998729"
        _add_hsn(sac, "SER", 1.0, j_tx, 0.0, j_c, j_s, j_tx + j_gst, sign=1.0)

    # Subtract Credit Notes (Sales Returns) from GSTR-1 Liability
    for sr in sales_returns:
        sr_tx = float(getattr(sr, "taxable_amount", 0.0) or 0.0)
        sr_c = float(getattr(sr, "total_cgst", 0.0) or 0.0)
        sr_s = float(getattr(sr, "total_sgst", 0.0) or 0.0)
        sr_i = float(getattr(sr, "total_igst", 0.0) or 0.0)
        sr_g = float(getattr(sr, "total_gst", 0.0) or 0.0)
        net_s_taxable -= sr_tx
        net_s_cgst -= sr_c
        net_s_sgst -= sr_s
        net_s_igst -= sr_i
        net_s_gst -= sr_g

        cust_gstin = (getattr(sr.customer, "gst", "") or "").strip().upper() if sr.customer else ""
        cdnr_rows.append({
            "Note Type": "Credit Note (Sales Return)",
            "Note No": sr.return_number,
            "Date": sr.date.strftime("%Y-%m-%d"),
            "Party": sr.customer.name if sr.customer else "Walk-in",
            "GSTIN": cust_gstin,
            "Taxable Value": round(sr_tx, 2),
            "CGST": round(sr_c, 2),
            "SGST": round(sr_s, 2),
            "IGST": round(sr_i, 2),
            "Total GST": round(sr_g, 2),
            "Note Total": round(float(sr.total_amount or 0.0), 2),
        })
        for it in (sr.items or []):
            r_raw = float(getattr(it, "gst_rate", 0.0) or 0.0)
            r_match = min(slabs, key=lambda x: abs(x - r_raw))
            it_tx = float(getattr(it, "taxable_value", 0.0) or 0.0)
            it_gst = float(getattr(it, "tax_amount", 0.0) or 0.0)
            it_c = float(getattr(it, "cgst_amount", 0.0) or 0.0)
            it_s = float(getattr(it, "sgst_amount", 0.0) or 0.0)
            it_i = float(getattr(it, "igst_amount", 0.0) or 0.0)
            sales_slab[r_match]["taxable"] -= it_tx
            sales_slab[r_match]["cgst"] -= it_c
            sales_slab[r_match]["sgst"] -= it_s
            sales_slab[r_match]["igst"] -= it_i
            sales_slab[r_match]["total_gst"] -= it_gst
            hsn = getattr(it, "hsn_code", None) or prod_hsn.get(it.product_id, "")
            _add_hsn(hsn, getattr(it, "unit", "NOS"), it.qty, it_tx, it_i, it_c, it_s, it_tx + it_gst, sign=-1.0)

    net_p_taxable = net_p_cgst = net_p_sgst = net_p_igst = net_p_gst = 0.0
    for p in purchases:
        p_tx = float(getattr(p, "taxable_amount", 0.0) or p.total_amount or 0.0)
        p_c = float(getattr(p, "total_cgst", 0.0) or 0.0)
        p_s = float(getattr(p, "total_sgst", 0.0) or 0.0)
        p_i = float(getattr(p, "total_igst", 0.0) or 0.0)
        p_g = float(getattr(p, "total_gst", 0.0) or 0.0)
        net_p_taxable += p_tx
        net_p_cgst += p_c
        net_p_sgst += p_s
        net_p_igst += p_i
        net_p_gst += p_g
        gst_type = getattr(p, "gst_type", "CGST+SGST")
        for it in (p.items or []):
            r_raw = float(getattr(it, "gst_rate", 0.0) or 0.0)
            r_match = min(slabs, key=lambda x: abs(x - r_raw))
            i_tx = float(getattr(it, "taxable_value", 0.0) or (it.qty * it.rate))
            i_g = float(getattr(it, "tax_amount", 0.0) or 0.0)
            i_c = float(getattr(it, "cgst_amount", 0.0) or (i_g / 2.0 if gst_type == "CGST+SGST" else 0.0))
            i_s = float(getattr(it, "sgst_amount", 0.0) or (i_g / 2.0 if gst_type == "CGST+SGST" else 0.0))
            i_i = float(getattr(it, "igst_amount", 0.0) or (i_g if gst_type != "CGST+SGST" else 0.0))
            purch_slab[r_match]["taxable"] += i_tx
            purch_slab[r_match]["cgst"] += i_c
            purch_slab[r_match]["sgst"] += i_s
            purch_slab[r_match]["igst"] += i_i
            purch_slab[r_match]["total_gst"] += i_g

    # Subtract Debit Notes (Purchase Returns) from ITC using actual item slabs
    for pr in purchase_returns:
        pr_tx = float(getattr(pr, "taxable_amount", 0.0) or 0.0)
        pr_c = float(getattr(pr, "total_cgst", 0.0) or 0.0)
        pr_s = float(getattr(pr, "total_sgst", 0.0) or 0.0)
        pr_i = float(getattr(pr, "total_igst", 0.0) or 0.0)
        pr_g = float(getattr(pr, "total_gst", 0.0) or 0.0)
        net_p_taxable -= pr_tx
        net_p_cgst -= pr_c
        net_p_sgst -= pr_s
        net_p_igst -= pr_i
        net_p_gst -= pr_g
        if getattr(pr, "items", None):
            for pr_it in pr.items:
                r_raw = float(getattr(pr_it, "gst_rate", 0.0) or 0.0)
                r_match = min(slabs, key=lambda x: abs(x - r_raw))
                it_tx = float(getattr(pr_it, "taxable_value", 0.0) or 0.0)
                it_c = float(getattr(pr_it, "cgst_amount", 0.0) or 0.0)
                it_s = float(getattr(pr_it, "sgst_amount", 0.0) or 0.0)
                it_i = float(getattr(pr_it, "igst_amount", 0.0) or 0.0)
                it_g = float(getattr(pr_it, "tax_amount", 0.0) or 0.0)
                purch_slab[r_match]["taxable"] -= it_tx
                purch_slab[r_match]["cgst"] -= it_c
                purch_slab[r_match]["sgst"] -= it_s
                purch_slab[r_match]["igst"] -= it_i
                purch_slab[r_match]["total_gst"] -= it_g
        else:
            r_est = round((pr_g / pr_tx) * 100.0, 2) if pr_tx > 0 else 18.0
            r_match = min(slabs, key=lambda x: abs(x - r_est))
            purch_slab[r_match]["taxable"] -= pr_tx
            purch_slab[r_match]["cgst"] -= pr_c
            purch_slab[r_match]["sgst"] -= pr_s
            purch_slab[r_match]["igst"] -= pr_i
            purch_slab[r_match]["total_gst"] -= pr_g
        cdnr_rows.append({
            "Note Type": "Debit Note (Purchase Return)",
            "Note No": pr.return_number,
            "Date": pr.date.strftime("%Y-%m-%d"),
            "Party": pr.supplier.name if pr.supplier else "Unknown",
            "GSTIN": (getattr(pr.supplier, "gst", "") or "").strip().upper() if pr.supplier else "",
            "Taxable Value": round(pr_tx, 2),
            "CGST": round(pr_c, 2),
            "SGST": round(pr_s, 2),
            "IGST": round(pr_i, 2),
            "Total GST": round(pr_g, 2),
            "Note Total": round(float(pr.total_amount or 0.0), 2),
        })

    gstr3b_rows = [
        {
            "Section": "3.1(a) Outward Taxable Supplies (Net of Credit Notes)",
            "Taxable Value": round(net_s_taxable, 2),
            "IGST": round(net_s_igst, 2),
            "CGST": round(net_s_cgst, 2),
            "SGST": round(net_s_sgst, 2),
            "Total Tax": round(net_s_gst, 2),
        },
        {
            "Section": "4(A) Eligible ITC (Net of Debit Notes)",
            "Taxable Value": round(net_p_taxable, 2),
            "IGST": round(net_p_igst, 2),
            "CGST": round(net_p_cgst, 2),
            "SGST": round(net_p_sgst, 2),
            "Total Tax": round(net_p_gst, 2),
        },
        {
            "Section": "6.1 Net GST Payable / (ITC Credit)",
            "Taxable Value": round(net_s_taxable - net_p_taxable, 2),
            "IGST": round(net_s_igst - net_p_igst, 2),
            "CGST": round(net_s_cgst - net_p_cgst, 2),
            "SGST": round(net_s_sgst - net_p_sgst, 2),
            "Total Tax": round(net_s_gst - net_p_gst, 2),
        },
    ]

    fp = to_dt.strftime("%m%Y")
    b2b_grouped = {}
    for r in b2b_rows:
        slab_items = b2b_inv_items.get(r["Invoice No"], {})
        if slab_items:
            itms = [
                {
                    "num": idx_i + 1,
                    "itm_det": {
                        "rt": rt_k,
                        "txval": vals["txval"],
                        "iamt": vals["iamt"],
                        "camt": vals["camt"],
                        "samt": vals["samt"],
                    },
                }
                for idx_i, (rt_k, vals) in enumerate(sorted(slab_items.items()))
            ]
        else:
            itms = [{
                "num": 1,
                "itm_det": {
                    "rt": 18.0,
                    "txval": r["Taxable Value"],
                    "iamt": r["IGST"],
                    "camt": r["CGST"],
                    "samt": r["SGST"],
                },
            }]
        b2b_grouped.setdefault(r["GSTIN"], []).append({
            "inum": r["Invoice No"],
            "idt": datetime.datetime.strptime(r["Date"], "%Y-%m-%d").strftime("%d-%m-%Y"),
            "val": r["Invoice Total"],
            "pos": r["POS"],
            "rchrg": "N",
            "inv_typ": "R",
            "itms": itms,
        })

    b2cs_gstn = [
        {
            "sply_ty": "INTER" if v["Supply Type"] == "Inter-State" else "INTRA",
            "rt": v.get("GST Rate", 18.0),
            "typ": v["Type"],
            "pos": v["POS"],
            "txval": v["Taxable Value"],
            "iamt": v["IGST"],
            "camt": v["CGST"],
            "samt": v["SGST"],
        }
        for v in b2cs_map.values()
    ]

    gstr1_cdnr = [
        {
            "ctin": n["GSTIN"],
            "nt": [{
                "ntty": "C" if "Credit" in n["Note Type"] else "D",
                "nt_num": n["Note No"],
                "nt_dt": datetime.datetime.strptime(n["Date"], "%Y-%m-%d").strftime("%d-%m-%Y"),
                "val": n["Note Total"],
                "txval": n["Taxable Value"],
                "iamt": n["IGST"],
                "camt": n["CGST"],
                "samt": n["SGST"],
            }],
        }
        for n in cdnr_rows if len(n.get("GSTIN", "")) == 15 and "Credit" in n.get("Note Type", "")
    ]

    gstr1_json = {
        "gstin": supplier_gstin,
        "fp": fp,
        "version": "GST3.0.4",
        "b2b": [{"ctin": ctin, "inv": invs} for ctin, invs in b2b_grouped.items()],
        "b2cl": b2cl_rows,
        "b2cs": b2cs_gstn,
        "cdnr": gstr1_cdnr,
        "hsn": {"data": list(hsn_map.values())},
    }

    eway_bills = []
    for s in sales:
        if float(s.total_amount or 0.0) >= 50000.0 or (getattr(s, "dispatch_doc_no", None)):
            cust_gstin = (getattr(s.customer, "gst", "") or "").strip().upper() if s.customer else ""
            to_state = int(_extract_state_code(cust_gstin, supp_pos))
            from_state = int(supp_pos) if str(supp_pos).isdigit() else 33
            item_list = [
                {
                    "productName": getattr(it, "product_name", "") or "Item",
                    "hsnCode": int((getattr(it, "hsn_code", None) or prod_hsn.get(it.product_id, "8517") or "8517")[:8]) if str(getattr(it, "hsn_code", None) or prod_hsn.get(it.product_id, "8517") or "8517").isdigit() else 8517,
                    "quantity": float(it.qty or 0.0),
                    "qtyUnit": (getattr(it, "unit", None) or "NOS")[:3].upper(),
                    "taxableAmount": round(float(getattr(it, "taxable_value", 0.0) or 0.0), 2),
                    "cgstRate": float(getattr(it, "gst_rate", 0.0) or 0.0) / 2.0 if getattr(s, "gst_type", "CGST+SGST") == "CGST+SGST" else 0.0,
                    "sgstRate": float(getattr(it, "gst_rate", 0.0) or 0.0) / 2.0 if getattr(s, "gst_type", "CGST+SGST") == "CGST+SGST" else 0.0,
                    "igstRate": float(getattr(it, "gst_rate", 0.0) or 0.0) if getattr(s, "gst_type", "CGST+SGST") != "CGST+SGST" else 0.0,
                }
                for it in (s.items or [])
            ]
            eway_bills.append({
                "supplyType": "O",
                "subSupplyType": 1,
                "docType": "INV",
                "docNo": s.invoice_number,
                "docDate": s.date.strftime("%d/%m/%Y"),
                "fromGstin": supplier_gstin or "URP",
                "fromTrdName": shop_info.get("shop_name", ""),
                "fromStateCode": from_state,
                "fromPincode": 600001,
                "toGstin": cust_gstin or "URP",
                "toTrdName": s.customer.name if s.customer else "Customer",
                "toStateCode": to_state,
                "toPincode": 600001,
                "hsnCode": item_list[0]["hsnCode"] if item_list else 8517,
                "totalValue": round(float(getattr(s, "taxable_amount", 0.0) or 0.0), 2),
                "cgstValue": round(float(getattr(s, "total_cgst", 0.0) or 0.0), 2),
                "sgstValue": round(float(getattr(s, "total_sgst", 0.0) or 0.0), 2),
                "igstValue": round(float(getattr(s, "total_igst", 0.0) or 0.0), 2),
                "totInvValue": round(float(s.total_amount or 0.0), 2),
                "transporterName": getattr(s, "dispatched_through", "") or "",
                "transDocNo": getattr(s, "dispatch_doc_no", "") or "",
                "itemList": item_list,
            })

    eway_json = {"version": "1.0.0421", "billLists": eway_bills}

    return {
        "sales": sales,
        "services": gst_services,
        "sales_returns": sales_returns,
        "purchases": purchases,
        "purchase_returns": purchase_returns,
        "sales_slab": sales_slab,
        "purch_slab": purch_slab,
        "net_s_taxable": round(net_s_taxable, 2),
        "net_s_gst": round(net_s_gst, 2),
        "net_p_taxable": round(net_p_taxable, 2),
        "net_p_gst": round(net_p_gst, 2),
        "b2b_rows": b2b_rows,
        "b2cl_rows": b2cl_rows,
        "b2cs_rows": list(b2cs_map.values()),
        "cdnr_rows": cdnr_rows,
        "hsn_rows": list(hsn_map.values()),
        "gstr3b_rows": gstr3b_rows,
        "gstr1_json": gstr1_json,
        "eway_json": eway_json,
    }


class ManualJournalDialog(QDialog):
    """Balanced Manual Journal / Contra Voucher Entry Dialog."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New Journal / Contra Voucher")
        self.setMinimumSize(680, 460)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Date:"))
        self.date_input = QDateEdit(QDate.currentDate())
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        top.addWidget(self.date_input)

        top.addWidget(QLabel("Type:"))
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Journal", "Contra"])
        top.addWidget(self.type_combo)

        top.addWidget(QLabel("Narration:"))
        self.narration_input = QLineEdit()
        self.narration_input.setPlaceholderText("e.g. Cash deposited to Bank / Year-end adjustment")
        top.addWidget(self.narration_input, 1)
        layout.addLayout(top)

        self.lines_table = QTableWidget(4, 3)
        self.lines_table.setHorizontalHeaderLabels(["Account", "Debit (₹)", "Credit (₹)"])
        self.lines_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.lines_table.setColumnWidth(1, 130)
        self.lines_table.setColumnWidth(2, 130)

        session = Session()
        try:
            ensure_default_accounts(session)
            accounts = session.query(Account).filter_by(is_active=True).order_by(Account.code).all()
            acct_items = [(f"{a.code} - {a.name} ({a.account_type})", a.id) for a in accounts]
        finally:
            session.close()

        for r in range(4):
            cb = QComboBox()
            cb.addItem("-- Select Account --", None)
            for label, aid in acct_items:
                cb.addItem(label, aid)
            dr = QDoubleSpinBox()
            dr.setRange(0, 99999999)
            dr.setDecimals(2)
            dr.valueChanged.connect(self._update_balance_lbl)
            cr = QDoubleSpinBox()
            cr.setRange(0, 99999999)
            cr.setDecimals(2)
            cr.valueChanged.connect(self._update_balance_lbl)
            self.lines_table.setCellWidget(r, 0, cb)
            self.lines_table.setCellWidget(r, 1, dr)
            self.lines_table.setCellWidget(r, 2, cr)

        layout.addWidget(self.lines_table, 1)

        bot = QHBoxLayout()
        self.bal_lbl = QLabel("Total Dr: ₹0.00 | Total Cr: ₹0.00")
        self.bal_lbl.setStyleSheet("font-weight: bold;")
        bot.addWidget(self.bal_lbl)
        bot.addStretch()

        save_btn = QPushButton("Post Voucher")
        save_btn.setProperty("class", "btn-success")
        save_btn.clicked.connect(self.save_voucher)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        bot.addWidget(save_btn)
        bot.addWidget(cancel_btn)
        layout.addLayout(bot)

    def _update_balance_lbl(self):
        td = tc = 0.0
        for r in range(self.lines_table.rowCount()):
            td += self.lines_table.cellWidget(r, 1).value()
            tc += self.lines_table.cellWidget(r, 2).value()
        color = "#16a34a" if abs(td - tc) <= 0.01 and td > 0 else "#dc2626"
        self.bal_lbl.setStyleSheet(f"font-weight: bold; color: {color};")
        self.bal_lbl.setText(f"Total Dr: ₹{format_inr(td)} | Total Cr: ₹{format_inr(tc)}")

    def save_voucher(self):
        tx_date = self.date_input.date().toPython()
        ok_p, msg_p = validate_period_open(tx_date)
        if not ok_p:
            QMessageBox.warning(self, "Period Locked", msg_p)
            return

        lines = []
        for r in range(self.lines_table.rowCount()):
            aid = self.lines_table.cellWidget(r, 0).currentData()
            dr = self.lines_table.cellWidget(r, 1).value()
            cr = self.lines_table.cellWidget(r, 2).value()
            if aid and (dr > 0 or cr > 0):
                lines.append((aid, dr, cr, self.narration_input.text().strip() or self.type_combo.currentText()))

        if not lines:
            QMessageBox.warning(self, "Validation", "Enter at least two balanced account lines.")
            return

        session = Session()
        try:
            narration = self.narration_input.text().strip() or f"Manual {self.type_combo.currentText()} Entry"
            je = post_journal_voucher(
                session,
                tx_date=tx_date,
                voucher_type=self.type_combo.currentText(),
                narration=narration,
                lines=lines,
                ref_type="manual",
                created_by="user",
            )
            record_audit_log(session, "POST_MANUAL_VOUCHER", "JournalEntry", entity_id=je.id, summary=f"{je.entry_number}: {narration}")
            session.commit()
            QMessageBox.information(self, "Posted", f"Voucher {je.entry_number} posted successfully.")
            self.accept()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to post voucher: {e}")
        finally:
            session.close()


class AccountingTab(QWidget):
    """Chart of Accounts and General Ledger Journal Vouchers viewer/editor."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        top = QHBoxLayout()
        title = QLabel("Double-Entry General Ledger & Chart of Accounts")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a;")
        top.addWidget(title)
        top.addStretch()

        btn_sync = QPushButton("Sync Missing Vouchers")
        btn_sync.setProperty("class", "btn-secondary")
        btn_sync.clicked.connect(self.sync_vouchers)
        btn_new_jv = QPushButton("+ New Journal / Contra")
        btn_new_jv.setProperty("class", "btn-success")
        btn_new_jv.clicked.connect(self.open_new_voucher)
        btn_add_acct = QPushButton("+ Add Ledger Account")
        btn_add_acct.setProperty("class", "btn-primary")
        btn_add_acct.clicked.connect(self.open_add_account)
        top.addWidget(btn_sync)
        top.addWidget(btn_new_jv)
        top.addWidget(btn_add_acct)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Horizontal)

        # Left: Chart of Accounts
        coa_box = QWidget()
        coa_l = QVBoxLayout(coa_box)
        coa_l.setContentsMargins(0, 0, 0, 0)
        coa_l.addWidget(QLabel("<b>Chart of Accounts</b>"))
        self.coa_table = QTableWidget(0, 4)
        self.coa_table.setHorizontalHeaderLabels(["Code", "Account Name", "Type", "Opening (₹)"])
        self.coa_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        _style_exec_table(self.coa_table)
        coa_l.addWidget(self.coa_table)
        splitter.addWidget(coa_box)

        # Right: Journal Vouchers + Lines
        jv_box = QWidget()
        jv_l = QVBoxLayout(jv_box)
        jv_l.setContentsMargins(0, 0, 0, 0)
        jv_l.addWidget(QLabel("<b>Journal Vouchers (Click row to inspect lines)</b>"))
        self.jv_table = QTableWidget(0, 5)
        self.jv_table.setHorizontalHeaderLabels(["Voucher No", "Date", "Type", "Ref", "Narration"])
        self.jv_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        _style_exec_table(self.jv_table)
        self.jv_table.itemSelectionChanged.connect(self.load_selected_lines)
        jv_l.addWidget(self.jv_table, 2)

        self.lines_table = QTableWidget(0, 4)
        self.lines_table.setHorizontalHeaderLabels(["Code", "Account", "Debit (₹)", "Credit (₹)"])
        self.lines_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        _style_exec_table(self.lines_table)
        jv_l.addWidget(self.lines_table, 1)
        splitter.addWidget(jv_box)
        splitter.setSizes([380, 620])
        layout.addWidget(splitter, 1)

    def refresh_data(self):
        session = Session()
        try:
            ensure_default_accounts(session)
            accts = session.query(Account).order_by(Account.code).all()
            self.coa_table.setRowCount(len(accts))
            for i, a in enumerate(accts):
                self.coa_table.setItem(i, 0, QTableWidgetItem(a.code))
                self.coa_table.setItem(i, 1, QTableWidgetItem(a.name))
                self.coa_table.setItem(i, 2, QTableWidgetItem(a.account_type))
                self.coa_table.setItem(i, 3, QTableWidgetItem(format_inr(a.opening_balance or 0.0)))

            jvs = session.query(JournalEntry).order_by(JournalEntry.date.desc(), JournalEntry.id.desc()).limit(250).all()
            self.jv_table.setRowCount(len(jvs))
            for i, j in enumerate(jvs):
                it0 = QTableWidgetItem(j.entry_number)
                it0.setData(Qt.UserRole, j.id)
                self.jv_table.setItem(i, 0, it0)
                self.jv_table.setItem(i, 1, QTableWidgetItem(j.date.strftime("%Y-%m-%d")))
                self.jv_table.setItem(i, 2, QTableWidgetItem(j.voucher_type))
                self.jv_table.setItem(i, 3, QTableWidgetItem(j.ref_type or "-"))
                self.jv_table.setItem(i, 4, QTableWidgetItem(j.narration or ""))
            self.lines_table.setRowCount(0)
        finally:
            session.close()

    def load_selected_lines(self):
        row = self.jv_table.currentRow()
        if row < 0:
            return
        je_id = self.jv_table.item(row, 0).data(Qt.UserRole)
        session = Session()
        try:
            lines = session.query(JournalLine).options(joinedload(JournalLine.account)).filter_by(entry_id=je_id).all()
            self.lines_table.setRowCount(len(lines))
            for i, l in enumerate(lines):
                self.lines_table.setItem(i, 0, QTableWidgetItem(l.account.code if l.account else ""))
                self.lines_table.setItem(i, 1, QTableWidgetItem(l.account.name if l.account else ""))
                self.lines_table.setItem(i, 2, QTableWidgetItem(format_inr(l.debit) if l.debit else "-"))
                self.lines_table.setItem(i, 3, QTableWidgetItem(format_inr(l.credit) if l.credit else "-"))
        finally:
            session.close()

    def sync_vouchers(self):
        session = Session()
        try:
            count = sync_missing_journal_vouchers(session)
            session.commit()
            QMessageBox.information(self, "Synced", f"Synchronized {count} historical transactions into General Ledger.")
            self.refresh_data()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Sync failed: {e}")
        finally:
            session.close()

    def open_new_voucher(self):
        dlg = ManualJournalDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.refresh_data()

    def open_add_account(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Ledger Account")
        form = QFormLayout(dlg)
        code_in = QLineEdit()
        name_in = QLineEdit()
        type_cb = QComboBox()
        type_cb.addItems(["Asset", "Liability", "Equity", "Income", "Expense"])
        op_in = QDoubleSpinBox()
        op_in.setRange(-99999999, 99999999)
        op_in.setDecimals(2)
        form.addRow("Code *:", code_in)
        form.addRow("Name *:", name_in)
        form.addRow("Type:", type_cb)
        form.addRow("Opening Bal:", op_in)
        btn = QPushButton("Create Account")
        btn.setProperty("class", "btn-success")
        form.addRow(btn)

        def _save():
            c, n = code_in.text().strip(), name_in.text().strip()
            if not c or not n:
                QMessageBox.warning(dlg, "Validation", "Code and Name are required.")
                return
            sess = Session()
            try:
                if sess.query(Account).filter((Account.code == c) | (Account.name == n)).first():
                    QMessageBox.warning(dlg, "Duplicate", "Code or Account Name already exists.")
                    return
                acct = Account(code=c, name=n, account_type=type_cb.currentText(), opening_balance=op_in.value())
                sess.add(acct)
                sess.flush()
                record_audit_log(sess, "CREATE_ACCOUNT", "Account", entity_id=acct.id, summary=f"{c} - {n} ({acct.account_type})")
                sess.commit()
                dlg.accept()
            finally:
                sess.close()

        btn.clicked.connect(_save)
        if dlg.exec() == QDialog.Accepted:
            self.refresh_data()


class FinancialStatementsTab(QWidget):
    """Trial Balance, Profit & Loss Statement, and Balance Sheet with PDF & Excel Export."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(QLabel("From:"))
        self.from_dt = QDateEdit(QDate.currentDate().addMonths(-1))
        self.from_dt.setCalendarPopup(True)
        self.from_dt.setDisplayFormat("yyyy-MM-dd")
        self.from_dt.setFixedWidth(122)
        bar.addWidget(self.from_dt)
        bar.addWidget(QLabel("To:"))
        self.to_dt = QDateEdit(QDate.currentDate())
        self.to_dt.setCalendarPopup(True)
        self.to_dt.setDisplayFormat("yyyy-MM-dd")
        self.to_dt.setFixedWidth(122)
        bar.addWidget(self.to_dt)

        btn_gen = QPushButton("Generate")
        btn_gen.setProperty("class", "btn-primary")
        btn_gen.clicked.connect(self.refresh_data)
        btn_pdf = QPushButton("Export PDF")
        btn_pdf.setProperty("class", "btn-secondary")
        btn_pdf.clicked.connect(self.export_current_pdf)
        btn_xls = QPushButton("Export Excel")
        btn_xls.setProperty("class", "btn-success")
        btn_xls.clicked.connect(self.export_all_excel)
        btn_close_fy = QPushButton("🔒 Close FY")
        btn_close_fy.setProperty("class", "btn-danger")
        btn_close_fy.clicked.connect(self.handle_close_fy)

        bar.addWidget(btn_gen)
        bar.addWidget(btn_pdf)
        bar.addWidget(btn_xls)
        bar.addWidget(btn_close_fy)
        bar.addStretch()
        layout.addLayout(bar)

        def _make_fs_kpi(title, val, accent):
            card = QFrame()
            card.setStyleSheet(
                f"QFrame {{ background-color: #f8fafc; border: 1px solid #e2e8f0; "
                f"border-top: 3px solid {accent}; border-radius: 10px; }}"
            )
            vl = QVBoxLayout(card)
            vl.setContentsMargins(12, 8, 12, 8)
            vl.setSpacing(2)
            t = QLabel(title)
            t.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #64748b; border: none;")
            v = QLabel(val)
            v.setStyleSheet(f"font-size: 15px; font-weight: 800; color: {accent}; border: none;")
            vl.addWidget(t)
            vl.addWidget(v)
            return card, v

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        kc1, self.fs_rev_lbl = _make_fs_kpi("TRADING REVENUE", "₹0.00", "#2563eb")
        kc2, self.fs_gp_lbl = _make_fs_kpi("GROSS PROFIT", "₹0.00", "#0f766e")
        kc3, self.fs_np_lbl = _make_fs_kpi("NET PROFIT / LOSS", "₹0.00", "#16a34a")
        kc4, self.fs_tb_lbl = _make_fs_kpi("TRIAL BALANCE", "PENDING", "#475569")
        for kc in (kc1, kc2, kc3, kc4):
            kpi_row.addWidget(kc, 1)
        layout.addLayout(kpi_row)

        self.subtabs = QTabWidget()

        self.tb_table = QTableWidget(0, 8)
        self.tb_table.setHorizontalHeaderLabels([
            "Code", "Account", "Type", "Opening Dr/Cr", "Period Dr (₹)", "Period Cr (₹)", "Closing Dr (₹)", "Closing Cr (₹)"
        ])
        self.tb_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        _style_exec_table(self.tb_table)
        self.subtabs.addTab(self.tb_table, "Trial Balance")

        self.pl_table = QTableWidget(0, 2)
        self.pl_table.setHorizontalHeaderLabels(["Particulars", "Amount (₹)"])
        self.pl_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.pl_table.setColumnWidth(1, 180)
        _style_exec_table(self.pl_table)
        self.subtabs.addTab(self.pl_table, "Profit && Loss")

        self.bs_table = QTableWidget(0, 3)
        self.bs_table.setHorizontalHeaderLabels(["Category", "Particulars", "Amount (₹)"])
        self.bs_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.bs_table.setColumnWidth(2, 180)
        _style_exec_table(self.bs_table)
        self.subtabs.addTab(self.bs_table, "Balance Sheet")

        # Day Book Sub-tab
        db_tab = QWidget()
        db_l = QVBoxLayout(db_tab)
        db_l.setContentsMargins(6, 6, 6, 6)
        db_bar = QHBoxLayout()
        db_bar.addWidget(QLabel("Voucher Type:"))
        self.db_type_cb = QComboBox()
        self.db_type_cb.addItems([
            "All", "Sales", "Purchase", "Service", "CreditNote", "DebitNote",
            "Receipt", "Payment", "Contra", "Expense", "Salary",
            "MoneyTransfer", "OpeningStock", "StockAdj", "Journal", "Closing"
        ])
        self.db_type_cb.currentIndexChanged.connect(self.refresh_data)
        db_bar.addWidget(self.db_type_cb)
        db_bar.addStretch()
        db_l.addLayout(db_bar)
        self.db_table = QTableWidget(0, 6)
        self.db_table.setHorizontalHeaderLabels(["Date", "Voucher #", "Type", "Narration", "Debit (₹)", "Credit (₹)"])
        self.db_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        _style_exec_table(self.db_table)
        db_l.addWidget(self.db_table, 1)
        self.subtabs.addTab(db_tab, "Day Book")

        # Cash Flow Statement Sub-tab
        self.cf_table = QTableWidget(0, 3)
        self.cf_table.setHorizontalHeaderLabels(["Activity", "Particulars", "Amount (₹)"])
        self.cf_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.cf_table.setColumnWidth(2, 180)
        _style_exec_table(self.cf_table)
        self.subtabs.addTab(self.cf_table, "Cash Flow")

        # Account General Ledger Sub-tab
        gl_tab = QWidget()
        gl_l = QVBoxLayout(gl_tab)
        gl_l.setContentsMargins(6, 6, 6, 6)
        gl_bar = QHBoxLayout()
        gl_bar.addWidget(QLabel("Select Account:"))
        self.gl_acc_cb = QComboBox()
        self.gl_acc_cb.currentIndexChanged.connect(self._refresh_account_ledger)
        gl_bar.addWidget(self.gl_acc_cb, 1)
        self.gl_open_lbl = QLabel("Opening: ₹0.00 | Closing: ₹0.00")
        self.gl_open_lbl.setStyleSheet("font-weight: 700; color: #0f766e;")
        gl_bar.addWidget(self.gl_open_lbl)
        gl_l.addLayout(gl_bar)
        self.gl_table = QTableWidget(0, 7)
        self.gl_table.setHorizontalHeaderLabels(["Date", "Voucher #", "Type", "Narration", "Debit (₹)", "Credit (₹)", "Balance"])
        self.gl_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        _style_exec_table(self.gl_table)
        gl_l.addWidget(self.gl_table, 1)
        self.subtabs.addTab(gl_tab, "Account Ledger")

        layout.addWidget(self.subtabs, 1)

    def handle_close_fy(self):
        mw = self.window()
        udata = getattr(mw, "user_data", None)
        if udata and not has_permission(udata, "accounting", "add"):
            QMessageBox.warning(self, "Access Denied", "You do not have permission to post Financial Year Closing entries.")
            return
        t_dt = self.to_dt.date().toPython()
        confirm = QMessageBox.question(
            self, "Confirm Financial Year Close",
            f"Close Financial Year up to {t_dt.strftime('%Y-%m-%d')}?\nThis transfers net P&L revenue/expenses into Retained Earnings (3002).",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return
        session = Session()
        try:
            u_info = get_current_user() or {}
            ok, msg = close_financial_year(session, t_dt, created_by=u_info.get("username", "admin"))
            if ok:
                session.commit()
                QMessageBox.information(self, "Financial Year Closed", msg)
                self.refresh_data()
            else:
                session.rollback()
                QMessageBox.warning(self, "FY Close", msg)
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to close FY: {e}")
        finally:
            session.close()

    def _refresh_account_ledger(self):
        code = self.gl_acc_cb.currentData() if hasattr(self, "gl_acc_cb") else None
        if not code:
            return
        f_dt = self.from_dt.date().toPython()
        t_dt = self.to_dt.date().toPython()
        session = Session()
        try:
            data = compute_account_ledger(session, code, f_dt, t_dt)
            rows = data.get("rows", [])
            self.gl_table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                bal_str = f"₹{format_inr(abs(r['balance']))} {r['balance_side']}"
                self.gl_table.setItem(i, 0, QTableWidgetItem(r["date"].strftime("%Y-%m-%d")))
                self.gl_table.setItem(i, 1, QTableWidgetItem(r["voucher_number"]))
                self.gl_table.setItem(i, 2, QTableWidgetItem(r["voucher_type"]))
                self.gl_table.setItem(i, 3, QTableWidgetItem(r["narration"]))
                self.gl_table.setItem(i, 4, _right_item(format_inr(r["debit"]) if r["debit"] else "-"))
                self.gl_table.setItem(i, 5, _right_item(format_inr(r["credit"]) if r["credit"] else "-"))
                self.gl_table.setItem(i, 6, _right_item(bal_str, bold=True))
            op = data.get("opening_balance", 0.0)
            cl = data.get("closing_balance", 0.0)
            op_s = f"₹{format_inr(abs(op))} {'Dr' if op >= 0 else 'Cr'}"
            cl_s = f"₹{format_inr(abs(cl))} {'Dr' if cl >= 0 else 'Cr'}"
            self.gl_open_lbl.setText(f"Opening: {op_s} | Closing: {cl_s}")
        finally:
            session.close()

    def refresh_data(self):
        f_dt = self.from_dt.date().toPython()
        t_dt = self.to_dt.date().toPython()
        session = Session()
        try:
            tb = compute_trial_balance(session, f_dt, t_dt)
            rows = tb["rows"]
            self.tb_table.setRowCount(len(rows) + 1)
            tot_p_dr = 0.0
            tot_p_cr = 0.0
            for i, r in enumerate(rows):
                tot_p_dr += r["period_dr"]
                tot_p_cr += r["period_cr"]
                o_txt = f"{format_inr(r['opening_dr'])} Dr" if r["opening_dr"] > 0 else (f"{format_inr(r['opening_cr'])} Cr" if r["opening_cr"] > 0 else "-")
                self.tb_table.setItem(i, 0, QTableWidgetItem(r["code"]))
                self.tb_table.setItem(i, 1, QTableWidgetItem(r["name"]))
                self.tb_table.setItem(i, 2, QTableWidgetItem(r["account_type"]))
                self.tb_table.setItem(i, 3, _right_item(o_txt))
                self.tb_table.setItem(i, 4, _right_item(format_inr(r["period_dr"])))
                self.tb_table.setItem(i, 5, _right_item(format_inr(r["period_cr"])))
                self.tb_table.setItem(i, 6, _right_item(format_inr(r["closing_dr"]), bold=True))
                self.tb_table.setItem(i, 7, _right_item(format_inr(r["closing_cr"]), bold=True))
            tr = len(rows)
            tot_lbl = QTableWidgetItem("TOTAL TRIAL BALANCE")
            f_b = tot_lbl.font()
            f_b.setBold(True)
            tot_lbl.setFont(f_b)
            status_txt = "BALANCED" if tb["is_balanced"] else "UNBALANCED"
            self.tb_table.setItem(tr, 1, tot_lbl)
            self.tb_table.setItem(tr, 2, _right_item(status_txt, bold=True, color="#15803d" if tb["is_balanced"] else "#dc2626"))
            self.tb_table.setItem(tr, 4, _right_item(format_inr(tot_p_dr), bold=True))
            self.tb_table.setItem(tr, 5, _right_item(format_inr(tot_p_cr), bold=True))
            self.tb_table.setItem(tr, 6, _right_item(format_inr(tb["total_closing_dr"]), bold=True))
            self.tb_table.setItem(tr, 7, _right_item(format_inr(tb["total_closing_cr"]), bold=True))
            for c in range(8):
                it = self.tb_table.item(tr, c)
                if it:
                    it.setBackground(QColor("#f1f5f9"))

            pl = compute_profit_and_loss(session, f_dt, t_dt)
            pl_rows = [
                ("Gross Sales Revenue (Excl. GST)", pl["gross_sales"], False),
                ("Less: Sales Returns / Credit Notes", -pl["sales_returns"], False),
                ("Net Sales", pl["net_sales"], False),
                ("Service & Repair Revenue", pl["service_income"], False),
                ("Other Direct Income", pl["other_income"], False),
                ("TOTAL TRADING REVENUE", pl["total_revenue"], True),
                ("Cost of Goods Sold (COGS)", pl["cogs"], False),
                ("Gross Purchases (Excl. GST)", pl["gross_purchases"], False),
                ("Less: Purchase Returns / Debit Notes", -pl["purchase_returns"], False),
                ("Net Purchases", pl["net_purchases"], False),
                ("GROSS PROFIT", pl["gross_profit"], True),
                ("Less: Operating Expenses", pl["operating_expenses"], False),
                ("Less: Staff Salaries & Payouts", pl["salary_expenses"], False),
                ("Less: Inventory Shrinkage / Adjustments", pl["stock_shrinkage"], False),
                ("Less: Total Indirect Expenses", pl["total_indirect_exp"], False),
                ("NET PROFIT / (LOSS)", pl["net_profit"], True),
            ]
            self.pl_table.setRowCount(len(pl_rows))
            for i, (lbl, val, is_hdr) in enumerate(pl_rows):
                it_l = QTableWidgetItem(lbl)
                it_v = _right_item(f"₹{format_inr(val)}", bold=is_hdr, color=("#15803d" if val >= 0 else "#dc2626") if is_hdr else None)
                if is_hdr:
                    f = it_l.font()
                    f.setBold(True)
                    it_l.setFont(f)
                    it_l.setBackground(QColor("#f1f5f9"))
                    it_v.setBackground(QColor("#f1f5f9"))
                self.pl_table.setItem(i, 0, it_l)
                self.pl_table.setItem(i, 1, it_v)

            bs = compute_balance_sheet(session, t_dt)
            bs_rows = [
                ("Asset", "Cash in Hand", bs["cash_balance"], False),
                ("Asset", "Bank Balances", bs["bank_balance"], False),
                ("Asset", "Accounts Receivable (Customers)", bs["receivables"], False),
                ("Asset", "Supplier Advances", bs.get("supplier_advances", 0.0), False),
                ("Asset", "Closing Inventory Valuation", bs["inventory_value"], False),
                ("Asset", "GST Input Credit (Net Asset)", bs["gst_itc_asset"], False),
                ("TOTAL", "TOTAL ASSETS", bs["total_assets"], True),
                ("Liability", "Accounts Payable (Suppliers)", bs["payables"], False),
                ("Liability", "Customer Advances", bs.get("customer_advances", 0.0), False),
                ("Liability", "Net GST Output Liability", bs["gst_payable"], False),
                ("TOTAL", "TOTAL LIABILITIES", bs["total_liabilities"], True),
                ("Equity", "Owner Capital / Opening Equity", bs.get("capital", 0.0), False),
                ("Equity", "Retained Earnings", bs.get("retained_earnings", 0.0), False),
                ("Equity", "Current Period Net Profit / (Loss)", bs["net_profit"], False),
                ("Equity", "TOTAL LIABILITIES & EQUITY", bs["total_liabilities"] + bs["equity_and_reserves"], True),
                ("Check", "Reconciliation Difference (Assets - L&E)", bs.get("difference", 0.0), False),
            ]
            self.bs_table.setRowCount(len(bs_rows))
            for i, (cat, lbl, val, is_hdr) in enumerate(bs_rows):
                it_c = QTableWidgetItem(cat)
                it_l = QTableWidgetItem(lbl)
                it_v = _right_item(f"₹{format_inr(val)}", bold=is_hdr)
                if is_hdr:
                    for it in (it_c, it_l):
                        f = it.font()
                        f.setBold(True)
                        it.setFont(f)
                        it.setBackground(QColor("#f1f5f9"))
                    it_v.setBackground(QColor("#f1f5f9"))
                self.bs_table.setItem(i, 0, it_c)
                self.bs_table.setItem(i, 1, it_l)
                self.bs_table.setItem(i, 2, it_v)

            # Populate Day Book
            vtype = self.db_type_cb.currentText() if hasattr(self, "db_type_cb") else "All"
            db_res = compute_day_book(session, f_dt, t_dt, None if vtype == "All" else vtype)
            db_rows = db_res.get("rows", []) if isinstance(db_res, dict) else (db_res or [])
            self.db_table.setRowCount(len(db_rows))
            for i, d_r in enumerate(db_rows):
                self.db_table.setItem(i, 0, QTableWidgetItem(d_r["date"].strftime("%Y-%m-%d")))
                self.db_table.setItem(i, 1, QTableWidgetItem(d_r["voucher_number"]))
                self.db_table.setItem(i, 2, QTableWidgetItem(d_r["voucher_type"]))
                self.db_table.setItem(i, 3, QTableWidgetItem(d_r["narration"]))
                self.db_table.setItem(i, 4, _right_item(format_inr(d_r["total_debit"])))
                self.db_table.setItem(i, 5, _right_item(format_inr(d_r["total_credit"])))

            # Populate Cash Flow Statement
            cf = compute_cash_flow_statement(session, f_dt, t_dt)
            cf_rows = [
                ("Opening", "Opening Cash & Bank Balance", cf["opening_cash_bank"], False),
                ("Operating", "Operating Cash Receipts", cf["operating_inflow"], False),
                ("Operating", "Operating Cash Payments", -cf["operating_outflow"], False),
                ("Operating", "NET OPERATING CASH FLOW", cf["net_operating"], True),
                ("Financing", "Financing / Capital / Transfer Net", cf["net_financing"], False),
                ("Closing", "NET CHANGE IN CASH & BANK", cf["net_change"], True),
                ("Closing", "CLOSING CASH & BANK BALANCE", cf["closing_cash_bank"], True),
            ]
            self.cf_table.setRowCount(len(cf_rows))
            for i, (act_c, lbl, val, is_hdr) in enumerate(cf_rows):
                it_a = QTableWidgetItem(act_c)
                it_l = QTableWidgetItem(lbl)
                it_v = _right_item(f"₹{format_inr(val)}", bold=is_hdr)
                if is_hdr:
                    for it in (it_a, it_l):
                        f = it.font()
                        f.setBold(True)
                        it.setFont(f)
                        it.setBackground(QColor("#f1f5f9"))
                    it_v.setBackground(QColor("#f1f5f9"))
                self.cf_table.setItem(i, 0, it_a)
                self.cf_table.setItem(i, 1, it_l)
                self.cf_table.setItem(i, 2, it_v)

            # Populate Account Ledger dropdown
            if hasattr(self, "gl_acc_cb"):
                prev_code = self.gl_acc_cb.currentData()
                self.gl_acc_cb.blockSignals(True)
                self.gl_acc_cb.clear()
                ensure_default_accounts(session)
                accts = session.query(Account).filter_by(is_active=True).order_by(Account.code).all()
                for a in accts:
                    self.gl_acc_cb.addItem(f"{a.code} - {a.name}", a.code)
                if prev_code:
                    idx_a = self.gl_acc_cb.findData(prev_code)
                    if idx_a >= 0:
                        self.gl_acc_cb.setCurrentIndex(idx_a)
                self.gl_acc_cb.blockSignals(False)

            if hasattr(self, "fs_rev_lbl"):
                self.fs_rev_lbl.setText(f"₹{format_inr(pl['total_revenue'])}")
                self.fs_gp_lbl.setText(f"₹{format_inr(pl['gross_profit'])}")
                np_c = "#15803d" if pl["net_profit"] >= 0 else "#dc2626"
                self.fs_np_lbl.setStyleSheet(f"font-size: 15px; font-weight: 800; color: {np_c}; border: none;")
                self.fs_np_lbl.setText(f"₹{format_inr(pl['net_profit'])}")
                tb_c = "#15803d" if tb["is_balanced"] else "#dc2626"
                self.fs_tb_lbl.setStyleSheet(f"font-size: 15px; font-weight: 800; color: {tb_c}; border: none;")
                self.fs_tb_lbl.setText("✓ BALANCED" if tb["is_balanced"] else "UNBALANCED")
            session.commit()
        finally:
            session.close()
        self._refresh_account_ledger()

    def _extract_table(self, tbl):
        headers = [tbl.horizontalHeaderItem(c).text() for c in range(tbl.columnCount())]
        rows = []
        for r in range(tbl.rowCount()):
            rows.append([tbl.item(r, c).text() if tbl.item(r, c) else "" for c in range(tbl.columnCount())])
        return headers, rows

    def export_current_pdf(self):
        idx = self.subtabs.currentIndex()
        tables = [self.tb_table, self.pl_table, self.bs_table, self.db_table, self.cf_table, self.gl_table]
        titles = ["Trial Balance", "Profit & Loss Statement", "Balance Sheet", "Day Book", "Cash Flow Statement", "Account Ledger"]
        tbl = tables[idx] if idx < len(tables) else self.tb_table
        title = titles[idx] if idx < len(titles) else "Financial Report"
        path, _ = QFileDialog.getSaveFileName(self, f"Save {title} PDF", f"{title.replace(' ', '_')}.pdf", "PDF Files (*.pdf)")
        if not path:
            return
        headers, rows = self._extract_table(tbl)
        session = Session()
        try:
            shop_info = _get_shop_info(session)
        finally:
            session.close()
        from utils.pdf_generator import generate_financial_statement_pdf
        sub = f"Period: {self.from_dt.date().toString('yyyy-MM-dd')} to {self.to_dt.date().toString('yyyy-MM-dd')}"
        generate_financial_statement_pdf(title, sub, headers, rows, shop_info, path)
        QMessageBox.information(self, "Exported", f"PDF saved to:\n{path}")

    def export_all_excel(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Financial Statements Excel", "Financial_Statements.xlsx", "Excel Files (*.xlsx)")
        if not path:
            return
        from utils.excel_utils import write_xlsx
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        tables = [
            ("Trial Balance", self.tb_table),
            ("Profit & Loss", self.pl_table),
            ("Balance Sheet", self.bs_table),
            ("Day Book", self.db_table),
            ("Cash Flow", self.cf_table),
            ("Account Ledger", self.gl_table),
        ]
        sheets = []
        for name, tbl in tables:
            h, r = self._extract_table(tbl)
            sheets.append((name[:31], h, r))
        write_xlsx(path, sheets)
        QMessageBox.information(self, "Exported", f"Excel saved to:\n{path}")


class AgeingReportTab(QWidget):
    """Receivables / Payables Ageing (0-30, 31-60, 61-90, 90+ days)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("Party Type:"))
        self.party_cb = QComboBox()
        self.party_cb.addItem("Customer Receivables", "customer")
        self.party_cb.addItem("Supplier Payables", "supplier")
        self.party_cb.currentIndexChanged.connect(self.refresh_data)
        bar.addWidget(self.party_cb)

        bar.addWidget(QLabel("As Of:"))
        self.as_of_dt = QDateEdit(QDate.currentDate())
        self.as_of_dt.setCalendarPopup(True)
        self.as_of_dt.setDisplayFormat("yyyy-MM-dd")
        bar.addWidget(self.as_of_dt)

        btn_load = QPushButton("Compute Ageing")
        btn_load.setProperty("class", "btn-primary")
        btn_load.clicked.connect(self.refresh_data)
        btn_pdf = QPushButton("Export PDF")
        btn_pdf.setProperty("class", "btn-secondary")
        btn_pdf.clicked.connect(self.export_pdf)
        bar.addWidget(btn_load)
        bar.addWidget(btn_pdf)
        bar.addStretch()
        layout.addLayout(bar)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Party Name", "Mobile", "0-30 Days", "31-60 Days", "61-90 Days", "90+ Days", "Total Open (₹)"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        _style_exec_table(self.table)
        layout.addWidget(self.table, 1)

    def refresh_data(self):
        ptype = self.party_cb.currentData() or "customer"
        as_of = self.as_of_dt.date().toPython()
        session = Session()
        try:
            rows = compute_aging_report(session, ptype, as_of)
            self.table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                self.table.setItem(i, 0, QTableWidgetItem(r["name"]))
                self.table.setItem(i, 1, QTableWidgetItem(r["mobile"] or "-"))
                self.table.setItem(i, 2, _right_item(format_inr(r["0_30"])))
                self.table.setItem(i, 3, _right_item(format_inr(r["31_60"])))
                self.table.setItem(i, 4, _right_item(format_inr(r["61_90"])))
                self.table.setItem(i, 5, _right_item(format_inr(r["90_plus"]), color="#dc2626" if r["90_plus"] > 0 else None))
                self.table.setItem(i, 6, _right_item(format_inr(r["total"]), bold=True))
        finally:
            session.close()

    def export_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Ageing Report PDF", "Ageing_Report.pdf", "PDF Files (*.pdf)")
        if not path:
            return
        headers = [self.table.horizontalHeaderItem(c).text() for c in range(self.table.columnCount())]
        rows = [[self.table.item(r, c).text() if self.table.item(r, c) else "" for c in range(self.table.columnCount())] for r in range(self.table.rowCount())]
        session = Session()
        try:
            shop_info = _get_shop_info(session)
        finally:
            session.close()
        from utils.pdf_generator import generate_financial_statement_pdf
        generate_financial_statement_pdf(
            f"{self.party_cb.currentText()} Ageing",
            f"As of {self.as_of_dt.date().toString('yyyy-MM-dd')}",
            headers, rows, shop_info, path
        )
        QMessageBox.information(self, "Exported", f"Ageing PDF saved to:\n{path}")


class AuditTrailTab(QWidget):
    """Immutable Audit Trail Viewer & Exporter."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        bar = QHBoxLayout()
        self.search_in = QLineEdit()
        self.search_in.setPlaceholderText("Filter by user, action, entity, or summary...")
        self.search_in.textChanged.connect(self.refresh_data)
        bar.addWidget(self.search_in, 1)

        btn_ref = QPushButton("Refresh Logs")
        btn_ref.setProperty("class", "btn-primary")
        btn_ref.clicked.connect(self.refresh_data)
        btn_pdf = QPushButton("Export Audit PDF")
        btn_pdf.setProperty("class", "btn-secondary")
        btn_pdf.clicked.connect(self.export_pdf)
        bar.addWidget(btn_ref)
        bar.addWidget(btn_pdf)
        layout.addLayout(bar)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Timestamp", "User", "Action", "Entity", "ID", "Summary"])
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        _style_exec_table(self.table)
        layout.addWidget(self.table, 1)

    def refresh_data(self):
        q_txt = self.search_in.text().strip().lower() if hasattr(self, "search_in") else ""
        session = Session()
        try:
            qry = session.query(AuditLog)
            if q_txt:
                like_pat = f"%{q_txt}%"
                qry = qry.filter(or_(
                    AuditLog.username.ilike(like_pat),
                    AuditLog.action.ilike(like_pat),
                    AuditLog.entity_type.ilike(like_pat),
                    AuditLog.summary.ilike(like_pat),
                ))
            logs = qry.order_by(AuditLog.timestamp.desc(), AuditLog.id.desc()).limit(500).all()
            self.table.setRowCount(len(logs))
            for i, l in enumerate(logs):
                ts = l.timestamp.strftime("%Y-%m-%d %H:%M:%S") if l.timestamp else "-"
                self.table.setItem(i, 0, QTableWidgetItem(ts))
                self.table.setItem(i, 1, QTableWidgetItem(l.username or "system"))
                self.table.setItem(i, 2, QTableWidgetItem(l.action or ""))
                self.table.setItem(i, 3, QTableWidgetItem(l.entity_type or ""))
                self.table.setItem(i, 4, QTableWidgetItem(str(l.entity_id or "-")))
                self.table.setItem(i, 5, QTableWidgetItem(l.summary or ""))
        finally:
            session.close()

    def export_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Audit Trail PDF", "Audit_Trail.pdf", "PDF Files (*.pdf)")
        if not path:
            return
        headers = [self.table.horizontalHeaderItem(c).text() for c in range(self.table.columnCount())]
        rows = [[self.table.item(r, c).text() if self.table.item(r, c) else "" for c in range(self.table.columnCount())] for r in range(self.table.rowCount())]
        session = Session()
        try:
            shop_info = _get_shop_info(session)
        finally:
            session.close()
        from utils.pdf_generator import generate_financial_statement_pdf
        generate_financial_statement_pdf("Audit Trail Report", "Recent system activity logs", headers, rows, shop_info, path)
        QMessageBox.information(self, "Exported", f"Audit PDF saved to:\n{path}")
