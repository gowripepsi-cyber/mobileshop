"""Quotations, Proforma Invoices & Delivery Challans Module with 1-Click Sales Invoice Conversion."""

import datetime
import os
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QDoubleSpinBox, QDateEdit, QTableWidget,
    QTableWidgetItem, QHeaderView, QTabWidget, QMessageBox, QFrame
)
from PySide6.QtCore import Qt, QDate
from sqlalchemy.orm import joinedload

from database import Session, generate_next_quotation_number, get_company_invoices_dir, record_audit_log
from models import QuotationMaster, QuotationItem, Customer, Product, Unit, Setting
from utils.formatters import format_inr, calculate_gst_line
from utils.pdf_generator import generate_quotation_pdf
from utils.permissions import has_permission
from ui.sales.sales_orders import SalesOrdersView


class QuotationsView(QWidget):
    """Manage Quotations, Proforma Invoices, and Delivery Challans."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items_list = []
        self.products_cache = {}
        self.init_ui()
        self.refresh_data()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        hdr = QLabel("Quotations, Proforma Invoices, Delivery Challans & Sales Orders")
        hdr.setStyleSheet("font-size: 18px; font-weight: bold; color: #0f172a;")
        layout.addWidget(hdr)

        self.tabs = QTabWidget()
        self.create_tab = QWidget()
        self.history_tab = QWidget()
        self.sales_orders_tab = SalesOrdersView(self)
        self.setup_create_tab()
        self.setup_history_tab()
        self.tabs.addTab(self.create_tab, "New Quotation / Challan")
        self.tabs.addTab(self.history_tab, "Quotations & Challans History")
        self.tabs.addTab(self.sales_orders_tab, "Sales Orders")
        self.tabs.currentChanged.connect(self._on_q_tab_changed)
        layout.addWidget(self.tabs, 1)

    def _on_q_tab_changed(self, idx):
        if idx == 1:
            self.load_history()
        elif idx == 2 and hasattr(self, "sales_orders_tab"):
            self.sales_orders_tab.refresh_data()

    def _check_perm(self, action):
        mw = self.window()
        udata = getattr(mw, "user_data", None)
        if udata and not has_permission(udata, "quotations", action):
            QMessageBox.warning(self, "Access Denied", f"You do not have permission to {action} Quotations/Challans.")
            return False
        return True

    def setup_create_tab(self):
        layout = QVBoxLayout(self.create_tab)
        layout.setSpacing(10)

        card = QFrame()
        card.setProperty("class", "CardFrame")
        grid = QGridLayout(card)
        grid.setSpacing(10)

        self.doc_no_input = QLineEdit()
        self.doc_type_combo = QComboBox()
        self.doc_type_combo.addItems(["Quotation", "Proforma Invoice", "Delivery Challan"])
        self.date_input = QDateEdit(QDate.currentDate())
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        self.valid_until_input = QDateEdit(QDate.currentDate().addDays(15))
        self.valid_until_input.setCalendarPopup(True)
        self.valid_until_input.setDisplayFormat("yyyy-MM-dd")
        self.customer_combo = QComboBox()
        self.customer_combo.setEditable(True)
        self.tax_mode_combo = QComboBox()
        self.tax_mode_combo.addItem("Inclusive (Rate = Amt + Tax)", "inclusive")
        self.tax_mode_combo.addItem("Exclusive (Amt + Tax)", "exclusive")
        self.tax_mode_combo.currentIndexChanged.connect(self.recalculate_table)

        self.notes_input = QLineEdit()
        self.notes_input.setPlaceholderText("Delivery terms, validity notes, payment conditions...")

        grid.addWidget(QLabel("Doc No *:"), 0, 0)
        grid.addWidget(self.doc_no_input, 0, 1)
        grid.addWidget(QLabel("Document Type:"), 0, 2)
        grid.addWidget(self.doc_type_combo, 0, 3)
        grid.addWidget(QLabel("Date:"), 0, 4)
        grid.addWidget(self.date_input, 0, 5)

        grid.addWidget(QLabel("Customer *:"), 1, 0)
        grid.addWidget(self.customer_combo, 1, 1)
        grid.addWidget(QLabel("Valid Until:"), 1, 2)
        grid.addWidget(self.valid_until_input, 1, 3)
        grid.addWidget(QLabel("Tax Method:"), 1, 4)
        grid.addWidget(self.tax_mode_combo, 1, 5)

        grid.addWidget(QLabel("Notes / Terms:"), 2, 0)
        grid.addWidget(self.notes_input, 2, 1, 1, 5)
        layout.addWidget(card)

        # Item entry bar
        bar_card = QFrame()
        bar_card.setProperty("class", "CardFrame")
        bar = QHBoxLayout(bar_card)
        bar.setSpacing(8)
        self.product_combo = QComboBox()
        self.product_combo.setEditable(True)
        self.product_combo.currentIndexChanged.connect(self._on_product_changed)
        self.qty_input = QDoubleSpinBox()
        self.qty_input.setRange(0.01, 999999)
        self.qty_input.setValue(1.0)
        self.qty_input.setFixedWidth(80)
        self.unit_combo = QComboBox()
        self.unit_combo.setFixedWidth(85)
        self.rate_input = QDoubleSpinBox()
        self.rate_input.setRange(0, 9999999)
        self.rate_input.setDecimals(2)
        self.rate_input.setFixedWidth(105)
        self.gst_combo = QComboBox()
        self.gst_combo.addItems(["18%", "12%", "5%", "28%", "0%"])
        self.gst_combo.setFixedWidth(75)
        add_btn = QPushButton("Add Item")
        add_btn.setProperty("class", "btn-warning")
        add_btn.clicked.connect(self.add_item)

        bar.addWidget(QLabel("Item:"))
        bar.addWidget(self.product_combo, 1)
        bar.addWidget(QLabel("Qty:"))
        bar.addWidget(self.qty_input)
        bar.addWidget(QLabel("Unit:"))
        bar.addWidget(self.unit_combo)
        bar.addWidget(QLabel("Rate:"))
        bar.addWidget(self.rate_input)
        bar.addWidget(QLabel("GST:"))
        bar.addWidget(self.gst_combo)
        bar.addWidget(add_btn)
        layout.addWidget(bar_card)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Item", "Qty", "Unit", "Rate (₹)", "Taxable (₹)", "GST (₹)", "Total (₹)"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table, 1)

        bot = QHBoxLayout()
        bot.addWidget(QLabel("Discount (₹):"))
        self.discount_input = QDoubleSpinBox()
        self.discount_input.setRange(0, 999999)
        self.discount_input.setDecimals(2)
        self.discount_input.setFixedWidth(110)
        self.discount_input.valueChanged.connect(self.update_summary)
        bot.addWidget(self.discount_input)

        self.summary_lbl = QLabel("Taxable: ₹0.00 | GST: ₹0.00 | Total: ₹0.00")
        self.summary_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #0f172a; margin-left: 12px;")
        bot.addWidget(self.summary_lbl)
        bot.addStretch()

        clear_btn = QPushButton("Clear")
        clear_btn.setProperty("class", "btn-secondary")
        clear_btn.clicked.connect(self.clear_form)
        self.save_btn = QPushButton("Save && Print PDF")
        self.save_btn.setProperty("class", "btn-success")
        self.save_btn.clicked.connect(self.save_quotation)
        bot.addWidget(clear_btn)
        bot.addWidget(self.save_btn)
        layout.addLayout(bot)

    def setup_history_tab(self):
        layout = QVBoxLayout(self.history_tab)
        bar = QHBoxLayout()
        btn_ref = QPushButton("Refresh")
        btn_ref.setProperty("class", "btn-secondary")
        btn_ref.clicked.connect(self.load_history)
        bar.addStretch()
        bar.addWidget(btn_ref)
        layout.addLayout(bar)

        self.history_table = QTableWidget(0, 7)
        self.history_table.setHorizontalHeaderLabels(["Doc No", "Date", "Type", "Customer", "Total (₹)", "Status", "Actions"])
        self.history_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.history_table.setColumnWidth(6, 260)
        self.history_table.verticalHeader().setVisible(False)
        layout.addWidget(self.history_table, 1)

    def refresh_data(self):
        session = Session()
        try:
            if not self.doc_no_input.text().strip():
                self.doc_no_input.setText(generate_next_quotation_number(session))
            self.customer_combo.clear()
            for c in session.query(Customer).order_by(Customer.name).all():
                self.customer_combo.addItem(f"{c.name} ({c.mobile})", c.id)

            self.product_combo.blockSignals(True)
            self.product_combo.clear()
            self.products_cache = {}
            for p in session.query(Product).order_by(Product.name).all():
                self.products_cache[p.id] = p
                self.product_combo.addItem(f"{p.name} ({p.brand or '-'})", p.id)
            self.product_combo.blockSignals(False)

            self.unit_combo.clear()
            units = [u.name for u in session.query(Unit).order_by(Unit.name).all()] or ["Pcs", "Nos"]
            self.unit_combo.addItems(units)
            self._on_product_changed()
        finally:
            session.close()

    def _on_product_changed(self):
        pid = self.product_combo.currentData()
        p = self.products_cache.get(pid)
        if p:
            self.rate_input.setValue(float(p.selling_price or 0.0))
            g_val = getattr(p, 'gst_rate', None)
            g_str = f"{float(g_val if g_val is not None else 18.0):g}%"
            if self.gst_combo.findText(g_str) >= 0:
                self.gst_combo.setCurrentText(g_str)

    def add_item(self):
        pid = self.product_combo.currentData()
        if not pid:
            return
        p = self.products_cache.get(pid)
        qty = self.qty_input.value()
        rate = self.rate_input.value()
        gst_rate = float(self.gst_combo.currentText().replace("%", "") or 0.0)
        self.items_list.append({
            "product_id": pid,
            "name": p.name if p else self.product_combo.currentText(),
            "hsn_code": (p.hsn_code if p else "") or "",
            "qty": qty,
            "unit": self.unit_combo.currentText() or "Pcs",
            "rate": rate,
            "gst_rate": gst_rate,
        })
        self.recalculate_table()

    def recalculate_table(self):
        tm = self.tax_mode_combo.currentData() or "inclusive"
        self.table.setRowCount(len(self.items_list))
        for i, it in enumerate(self.items_list):
            calc = calculate_gst_line(it["rate"], it["qty"], it["gst_rate"], "CGST+SGST", gst_enabled=(it["gst_rate"] > 0), tax_mode=tm)
            it["taxable_value"] = calc["taxable_value"]
            it["tax_amount"] = calc["tax_amount"]
            it["total"] = calc["total"]
            self.table.setItem(i, 0, QTableWidgetItem(it["name"]))
            self.table.setItem(i, 1, QTableWidgetItem(f"{it['qty']:g}"))
            self.table.setItem(i, 2, QTableWidgetItem(it["unit"]))
            self.table.setItem(i, 3, QTableWidgetItem(f"{it['rate']:.2f}"))
            self.table.setItem(i, 4, QTableWidgetItem(f"{it['taxable_value']:.2f}"))
            self.table.setItem(i, 5, QTableWidgetItem(f"{it['tax_amount']:.2f}"))
            self.table.setItem(i, 6, QTableWidgetItem(f"{it['total']:.2f}"))
        self.update_summary()

    def update_summary(self):
        taxable = round(sum(it.get("taxable_value", 0.0) for it in self.items_list), 2)
        gst = round(sum(it.get("tax_amount", 0.0) for it in self.items_list), 2)
        raw_tot = sum(it.get("total", 0.0) for it in self.items_list)
        disc = self.discount_input.value()
        total = max(0.0, round(raw_tot - disc, 2))
        self.summary_lbl.setText(f"Taxable: ₹{format_inr(taxable)} | GST: ₹{format_inr(gst)} | Total: ₹{format_inr(total)}")
        return taxable, gst, disc, total

    def clear_form(self):
        self.items_list.clear()
        self.discount_input.setValue(0.0)
        self.notes_input.clear()
        self.doc_no_input.clear()
        self.recalculate_table()
        self.refresh_data()

    def save_quotation(self):
        if not self._check_perm("add"):
            return
        doc_no = self.doc_no_input.text().strip()
        cust_id = self.customer_combo.currentData()
        if not doc_no or not self.items_list:
            QMessageBox.warning(self, "Validation", "Enter Document No and add at least one item.")
            return
        taxable, gst, disc, total = self.update_summary()
        q_date = self.date_input.date().toPython()
        val_date = self.valid_until_input.date().toPython()
        doc_type = self.doc_type_combo.currentText()

        session = Session()
        try:
            if session.query(QuotationMaster).filter_by(doc_number=doc_no).first():
                QMessageBox.warning(self, "Duplicate", f"Document {doc_no} already exists.")
                return
            if not cust_id:
                c_def = session.query(Customer).first()
                cust_id = c_def.id if c_def else None
            cust = session.query(Customer).get(cust_id) if cust_id else None

            raw_notes = self.notes_input.text().strip()
            if disc > 0:
                disc_note = f"Discount Applied: ₹{disc:.2f}"
                raw_notes = f"{raw_notes} | {disc_note}" if raw_notes else disc_note

            qm = QuotationMaster(
                doc_number=doc_no,
                doc_type=doc_type,
                date=q_date,
                valid_until=val_date,
                customer_id=cust_id,
                gst_enabled=(gst > 0),
                tax_mode=self.tax_mode_combo.currentData() or "inclusive",
                discount=disc,
                total_amount=total,
                taxable_amount=taxable,
                total_cgst=round(gst / 2.0, 2),
                total_sgst=round(gst - round(gst / 2.0, 2), 2),
                total_gst=gst,
                status="Open",
                notes=raw_notes or None,
            )
            session.add(qm)
            session.flush()

            pdf_items = []
            for it in self.items_list:
                c_half = round(it["tax_amount"] / 2.0, 2)
                session.add(QuotationItem(
                    quotation_id=qm.id,
                    product_id=it["product_id"],
                    qty=it["qty"],
                    unit=it["unit"],
                    rate=it["rate"],
                    hsn_code=it.get("hsn_code") or None,
                    gst_rate=it["gst_rate"],
                    tax_amount=it["tax_amount"],
                    taxable_value=it["taxable_value"],
                    cgst_amount=c_half,
                    sgst_amount=round(it["tax_amount"] - c_half, 2),
                ))
                pdf_items.append({
                    "product_name": it["name"],
                    "hsn_code": it.get("hsn_code", ""),
                    "quantity": it["qty"],
                    "unit": it["unit"],
                    "unit_price": it["rate"],
                    "gst_rate": it["gst_rate"],
                    "total_price": it["total"],
                })

            record_audit_log(session, "CREATE_QUOTATION", "QuotationMaster", entity_id=qm.id, summary=f"{doc_type} {doc_no}: Total=₹{total:.2f}")
            session.commit()

            def _set(k, d=""):
                r = session.query(Setting).filter_by(key=k).first()
                return (r.value or d) if r else d

            shop_info = {"shop_name": _set("shop_name", "Shop"), "address": _set("shop_address"), "phone": _set("shop_contact"), "gstin": _set("shop_gst")}
            doc_data = {
                "quotation_no": doc_no,
                "doc_type": doc_type,
                "date": q_date.strftime("%Y-%m-%d"),
                "valid_until": val_date.strftime("%Y-%m-%d"),
                "status": "Open",
                "customer_name": cust.name if cust else "Walk-in",
                "customer_phone": cust.mobile if cust else "-",
                "notes": qm.notes or "",
                "taxable_amount": taxable,
                "total_gst": gst,
                "discount": disc,
                "total_amount": total,
            }
            out_path = os.path.abspath(os.path.join(get_company_invoices_dir(), f"{doc_no}.pdf"))
            generate_quotation_pdf(doc_data, pdf_items, shop_info, out_path)
            QMessageBox.information(self, "Saved", f"{doc_type} {doc_no} saved.\nPDF: {out_path}")
            try:
                os.startfile(out_path)
            except Exception:
                pass
            self.clear_form()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to save document: {e}")
        finally:
            session.close()

    def load_history(self):
        session = Session()
        try:
            qms = session.query(QuotationMaster).options(joinedload(QuotationMaster.customer)).order_by(QuotationMaster.id.desc()).limit(200).all()
            self.history_table.setRowCount(len(qms))
            for i, q in enumerate(qms):
                self.history_table.setItem(i, 0, QTableWidgetItem(q.doc_number))
                self.history_table.setItem(i, 1, QTableWidgetItem(q.date.strftime("%Y-%m-%d")))
                self.history_table.setItem(i, 2, QTableWidgetItem(q.doc_type))
                self.history_table.setItem(i, 3, QTableWidgetItem(q.customer.name if q.customer else "-"))
                self.history_table.setItem(i, 4, QTableWidgetItem(format_inr(q.total_amount)))
                self.history_table.setItem(i, 5, QTableWidgetItem(q.status))

                w = QWidget()
                hl = QHBoxLayout(w)
                hl.setContentsMargins(2, 2, 2, 2)
                hl.setSpacing(4)
                btn_pdf = QPushButton("PDF")
                btn_pdf.setProperty("class", "btn-secondary")
                btn_pdf.clicked.connect(lambda _=False, qid=q.id: self.print_quotation(qid))
                btn_conv = QPushButton("Convert to Sale")
                btn_conv.setProperty("class", "btn-success")
                btn_conv.clicked.connect(lambda _=False, qid=q.id: self.convert_to_sale(qid))
                btn_del = QPushButton("Del")
                btn_del.setProperty("class", "btn-danger")
                btn_del.clicked.connect(lambda _=False, qid=q.id: self.delete_quotation(qid))
                hl.addWidget(btn_pdf)
                hl.addWidget(btn_conv)
                hl.addWidget(btn_del)
                self.history_table.setCellWidget(i, 6, w)
        finally:
            session.close()

    def print_quotation(self, qid):
        session = Session()
        try:
            qm = session.query(QuotationMaster).options(
                joinedload(QuotationMaster.customer),
                joinedload(QuotationMaster.items).joinedload(QuotationItem.product),
            ).get(qid)
            if not qm:
                return
            def _set(k, d=""):
                r = session.query(Setting).filter_by(key=k).first()
                return (r.value or d) if r else d
            shop_info = {"shop_name": _set("shop_name", "Shop"), "address": _set("shop_address"), "phone": _set("shop_contact"), "gstin": _set("shop_gst")}
            items = [{
                "product_name": it.product.name if it.product else f"Item #{it.product_id}",
                "hsn_code": it.hsn_code or "",
                "quantity": it.qty, "unit": it.unit, "unit_price": it.rate,
                "gst_rate": it.gst_rate, "total_price": round((it.taxable_value or 0) + (it.tax_amount or 0), 2),
            } for it in qm.items]
            doc_data = {
                "quotation_no": qm.doc_number, "doc_type": qm.doc_type,
                "date": qm.date.strftime("%Y-%m-%d"),
                "valid_until": qm.valid_until.strftime("%Y-%m-%d") if qm.valid_until else "-",
                "status": qm.status, "customer_name": qm.customer.name if qm.customer else "Walk-in",
                "customer_phone": qm.customer.mobile if qm.customer else "-",
                "notes": qm.notes or "", "taxable_amount": qm.taxable_amount,
                "total_gst": qm.total_gst, "discount": 0.0, "total_amount": qm.total_amount,
            }
            out_path = os.path.abspath(os.path.join(get_company_invoices_dir(), f"{qm.doc_number}.pdf"))
            generate_quotation_pdf(doc_data, items, shop_info, out_path)
            QMessageBox.information(self, "PDF Ready", f"Generated at:\n{out_path}")
            try:
                os.startfile(out_path)
            except Exception:
                pass
        finally:
            session.close()

    def convert_to_sale(self, qid):
        if not self._check_perm("edit"):
            return
        session = Session()
        try:
            qm = session.query(QuotationMaster).options(
                joinedload(QuotationMaster.items).joinedload(QuotationItem.product)
            ).get(qid)
            if not qm:
                return
            q_data = {
                "quotation_id": qm.id,
                "customer_id": qm.customer_id,
                "discount": 0.0,
                "items": [{
                    "product_id": it.product_id,
                    "name": it.product.name if it.product else f"Item #{it.product_id}",
                    "qty": float(it.qty or 1.0),
                    "unit": it.unit or "Pcs",
                    "rate": float(it.rate or 0.0),
                    "gst_rate": float(it.gst_rate or 0.0),
                    "discount": 0.0,
                } for it in qm.items if it.product_id],
            }
            qm.status = "Converted"
            record_audit_log(session, "CONVERT_QUOTATION", "QuotationMaster", entity_id=qm.id, summary=f"Converted {qm.doc_number} to Sales Invoice")
            session.commit()
        finally:
            session.close()

        mw = self.window()
        if hasattr(mw, "open_sales_from_quotation"):
            mw.open_sales_from_quotation(q_data)
        self.load_history()

    def delete_quotation(self, qid):
        if not self._check_perm("delete"):
            return
        session = Session()
        try:
            qm = session.query(QuotationMaster).get(qid)
            if qm:
                qno = qm.doc_number
                session.delete(qm)
                record_audit_log(session, "DELETE_QUOTATION", "QuotationMaster", entity_id=qid, summary=f"Deleted {qno}")
                session.commit()
                self.load_history()
        finally:
            session.close()
