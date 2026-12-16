"""Sales Orders Module with 1-Click Sales Invoice Conversion."""

import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QDoubleSpinBox, QDateEdit, QTableWidget,
    QTableWidgetItem, QHeaderView, QMessageBox, QFrame
)
from PySide6.QtCore import Qt, QDate
from sqlalchemy.orm import joinedload

from database import Session, generate_next_sales_order_number, record_audit_log
from models import SalesOrderMaster, SalesOrderItem, Customer, Product, Unit, Godown
from utils.formatters import format_inr
from utils.permissions import has_permission


class SalesOrdersView(QWidget):
    """Create, track, and convert customer Sales Orders into Sales Invoices."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.so_items = []
        self.products_cache = {}
        self.init_ui()
        self.refresh_data()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        # Header Form
        card = QFrame()
        card.setProperty("class", "CardFrame")
        grid = QGridLayout(card)
        grid.setSpacing(8)

        self.so_no_input = QLineEdit()
        self.date_input = QDateEdit(QDate.currentDate())
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        self.exp_date_input = QDateEdit(QDate.currentDate().addDays(7))
        self.exp_date_input.setCalendarPopup(True)
        self.exp_date_input.setDisplayFormat("yyyy-MM-dd")

        self.customer_combo = QComboBox()
        self.customer_combo.setEditable(True)
        self.godown_combo = QComboBox()
        self.notes_input = QLineEdit()
        self.notes_input.setPlaceholderText("Delivery instructions, advance commitment, PO ref...")

        grid.addWidget(QLabel("SO No *:"), 0, 0)
        grid.addWidget(self.so_no_input, 0, 1)
        grid.addWidget(QLabel("Order Date:"), 0, 2)
        grid.addWidget(self.date_input, 0, 3)
        grid.addWidget(QLabel("Expected Delivery:"), 0, 4)
        grid.addWidget(self.exp_date_input, 0, 5)

        grid.addWidget(QLabel("Customer *:"), 1, 0)
        grid.addWidget(self.customer_combo, 1, 1, 1, 2)
        grid.addWidget(QLabel("Godown:"), 1, 3)
        grid.addWidget(self.godown_combo, 1, 4, 1, 2)

        grid.addWidget(QLabel("Notes:"), 2, 0)
        grid.addWidget(self.notes_input, 2, 1, 1, 5)
        layout.addWidget(card)

        # Add Item Bar
        bar_card = QFrame()
        bar_card.setProperty("class", "CardFrame")
        bar = QHBoxLayout(bar_card)
        bar.setSpacing(8)
        self.product_combo = QComboBox()
        self.product_combo.setEditable(True)
        self.product_combo.currentIndexChanged.connect(self._on_prod_changed)
        self.qty_input = QDoubleSpinBox()
        self.qty_input.setRange(0.01, 999999)
        self.qty_input.setValue(1.0)
        self.unit_combo = QComboBox()
        self.rate_input = QDoubleSpinBox()
        self.rate_input.setRange(0, 99999999)
        self.rate_input.setDecimals(2)
        self.gst_input = QDoubleSpinBox()
        self.gst_input.setRange(0, 100)
        self.gst_input.setValue(18.0)

        btn_add = QPushButton("+ Add Item")
        btn_add.setProperty("class", "btn-warning")
        btn_add.clicked.connect(self.add_line)

        bar.addWidget(QLabel("Product:"))
        bar.addWidget(self.product_combo, 3)
        bar.addWidget(QLabel("Qty:"))
        bar.addWidget(self.qty_input)
        bar.addWidget(QLabel("Unit:"))
        bar.addWidget(self.unit_combo)
        bar.addWidget(QLabel("Rate:"))
        bar.addWidget(self.rate_input)
        bar.addWidget(QLabel("GST%:"))
        bar.addWidget(self.gst_input)
        bar.addWidget(btn_add)
        layout.addWidget(bar_card)

        # Current Order Items Table
        self.items_table = QTableWidget(0, 6)
        self.items_table.setHorizontalHeaderLabels(["Product", "Qty", "Unit", "Rate (₹)", "GST %", "Line Total (₹)"])
        self.items_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.items_table.verticalHeader().setVisible(False)
        self.items_table.setMaximumHeight(165)
        layout.addWidget(self.items_table)

        act_row = QHBoxLayout()
        self.total_lbl = QLabel("Order Total: ₹0.00")
        self.total_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #0f766e;")
        act_row.addWidget(self.total_lbl)
        act_row.addStretch()

        btn_clear = QPushButton("Clear")
        btn_clear.setProperty("class", "btn-secondary")
        btn_clear.clicked.connect(self.clear_form)
        self.save_btn = QPushButton("Save Sales Order")
        self.save_btn.setProperty("class", "btn-success")
        self.save_btn.clicked.connect(self.save_sales_order)
        act_row.addWidget(btn_clear)
        act_row.addWidget(self.save_btn)
        layout.addLayout(act_row)

        # Saved Sales Orders Table
        layout.addWidget(QLabel("<b>Sales Orders Register:</b>"))
        self.history_table = QTableWidget(0, 8)
        self.history_table.setHorizontalHeaderLabels([
            "SO #", "Date", "Expected", "Customer", "Status", "Total (₹)", "Convert", "Action"
        ])
        self.history_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.history_table.verticalHeader().setVisible(False)
        layout.addWidget(self.history_table, 1)

    def _check_perm(self, action):
        mw = self.window()
        udata = getattr(mw, "user_data", None)
        if udata and not has_permission(udata, "quotations", action):
            QMessageBox.warning(self, "Access Denied", f"You do not have permission to {action} Sales Orders.")
            return False
        return True

    def refresh_data(self):
        session = Session()
        try:
            if not self.so_no_input.text().strip():
                self.so_no_input.setText(generate_next_sales_order_number(session))
            self.customer_combo.clear()
            for c in session.query(Customer).order_by(Customer.name).all():
                self.customer_combo.addItem(f"{c.name} ({c.mobile or ''})", c.id)

            self.godown_combo.clear()
            self.godown_combo.addItem("Main Shop (Default)", None)
            for g in session.query(Godown).filter_by(is_active=True).order_by(Godown.name).all():
                self.godown_combo.addItem(g.name, g.id)

            self.product_combo.blockSignals(True)
            self.product_combo.clear()
            self.products_cache = {}
            for p in session.query(Product).order_by(Product.name).all():
                self.products_cache[p.id] = p
                self.product_combo.addItem(f"{p.name} ({p.brand or '-'})", p.id)
            self.product_combo.blockSignals(False)
            self._on_prod_changed()
        finally:
            session.close()
        self.load_history()

    def _on_prod_changed(self):
        pid = self.product_combo.currentData()
        prod = self.products_cache.get(pid)
        if not prod:
            return
        self.rate_input.setValue(float(prod.selling_price or 0.0))
        self.gst_input.setValue(float(getattr(prod, "gst_rate", 18.0) or 18.0))
        self.unit_combo.clear()
        self.unit_combo.addItem(prod.unit or "Pcs")
        if prod.sub_unit and prod.sub_unit != prod.unit:
            self.unit_combo.addItem(prod.sub_unit)

    def add_line(self):
        pid = self.product_combo.currentData()
        prod = self.products_cache.get(pid)
        if not prod:
            return
        qty = float(self.qty_input.value())
        rate = float(self.rate_input.value())
        self.so_items.append({
            "product_id": pid,
            "name": prod.name,
            "qty": qty,
            "unit": self.unit_combo.currentText() or "Pcs",
            "rate": rate,
            "gst_rate": float(self.gst_input.value()),
            "total": round(qty * rate, 2),
        })
        self.update_table()

    def update_table(self):
        self.items_table.setRowCount(len(self.so_items))
        tot = 0.0
        for i, it in enumerate(self.so_items):
            tot += it["total"]
            self.items_table.setItem(i, 0, QTableWidgetItem(it["name"]))
            self.items_table.setItem(i, 1, QTableWidgetItem(f"{it['qty']:g}"))
            self.items_table.setItem(i, 2, QTableWidgetItem(it["unit"]))
            self.items_table.setItem(i, 3, QTableWidgetItem(format_inr(it["rate"])))
            self.items_table.setItem(i, 4, QTableWidgetItem(f"{it['gst_rate']:.0f}%"))
            self.items_table.setItem(i, 5, QTableWidgetItem(format_inr(it["total"])))
        self.total_lbl.setText(f"Order Total: ₹{format_inr(tot)}")

    def clear_form(self):
        self.so_items.clear()
        self.notes_input.clear()
        self.so_no_input.clear()
        self.update_table()
        self.refresh_data()

    def save_sales_order(self):
        if not self._check_perm("add"):
            return
        so_no = self.so_no_input.text().strip()
        cid = self.customer_combo.currentData()
        if not so_no or not cid or not self.so_items:
            QMessageBox.warning(self, "Validation", "SO No, Customer, and at least one item are required.")
            return
        session = Session()
        try:
            if session.query(SalesOrderMaster).filter_by(so_number=so_no).first():
                QMessageBox.warning(self, "Duplicate", f"Sales Order {so_no} already exists.")
                return
            tot = round(sum(it["total"] for it in self.so_items), 2)
            so = SalesOrderMaster(
                so_number=so_no,
                date=self.date_input.date().toPython(),
                expected_date=self.exp_date_input.date().toPython(),
                customer_id=cid,
                godown_id=self.godown_combo.currentData(),
                status="Open",
                total_amount=tot,
                notes=self.notes_input.text().strip() or None,
            )
            session.add(so)
            session.flush()
            for it in self.so_items:
                session.add(SalesOrderItem(
                    sales_order_id=so.id,
                    product_id=it["product_id"],
                    qty=it["qty"],
                    rate=it["rate"],
                    unit=it["unit"],
                    gst_rate=it["gst_rate"],
                ))
            record_audit_log(session, "CREATE_SALES_ORDER", "SalesOrderMaster", entity_id=so.id, summary=f"Created Sales Order {so_no} Total ₹{tot:.2f}")
            session.commit()
            QMessageBox.information(self, "Saved", f"Sales Order {so_no} saved.")
            self.clear_form()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to save Sales Order: {e}")
        finally:
            session.close()

    def load_history(self):
        session = Session()
        try:
            orders = session.query(SalesOrderMaster).options(
                joinedload(SalesOrderMaster.customer)
            ).order_by(SalesOrderMaster.id.desc()).limit(150).all()
            self.history_table.setRowCount(len(orders))
            for i, o in enumerate(orders):
                self.history_table.setItem(i, 0, QTableWidgetItem(o.so_number))
                self.history_table.setItem(i, 1, QTableWidgetItem(o.date.strftime("%Y-%m-%d") if o.date else "-"))
                self.history_table.setItem(i, 2, QTableWidgetItem(o.expected_date.strftime("%Y-%m-%d") if o.expected_date else "-"))
                self.history_table.setItem(i, 3, QTableWidgetItem(o.customer.name if o.customer else "-"))
                self.history_table.setItem(i, 4, QTableWidgetItem(o.status))
                self.history_table.setItem(i, 5, QTableWidgetItem(format_inr(o.total_amount)))

                btn_conv = QPushButton("-> Invoice")
                btn_conv.setProperty("class", "btn-success")
                btn_conv.setEnabled(o.status == "Open")
                btn_conv.clicked.connect(lambda _=False, oid=o.id: self.convert_to_sale(oid))
                self.history_table.setCellWidget(i, 6, btn_conv)

                btn_del = QPushButton("Delete")
                btn_del.setProperty("class", "btn-danger")
                btn_del.clicked.connect(lambda _=False, oid=o.id: self.delete_sales_order(oid))
                self.history_table.setCellWidget(i, 7, btn_del)
        finally:
            session.close()

    def convert_to_sale(self, so_id):
        if not self._check_perm("edit"):
            return
        session = Session()
        try:
            so = session.query(SalesOrderMaster).options(
                joinedload(SalesOrderMaster.items).joinedload(SalesOrderItem.product)
            ).get(so_id)
            if not so:
                return
            so_data = {
                "sales_order_id": so.id,
                "customer_id": so.customer_id,
                "discount": 0.0,
                "items": [{
                    "product_id": it.product_id,
                    "name": it.product.name if it.product else f"Item #{it.product_id}",
                    "qty": float(it.qty or 1.0),
                    "unit": it.unit or "Pcs",
                    "rate": float(it.rate or 0.0),
                    "gst_rate": float(it.gst_rate or 18.0),
                    "discount": 0.0,
                } for it in (so.items or []) if it.product_id],
            }
            so.status = "Converted"
            record_audit_log(session, "CONVERT_SALES_ORDER", "SalesOrderMaster", entity_id=so.id, summary=f"Converted {so.so_number} to Sales Invoice")
            session.commit()
        finally:
            session.close()

        mw = self.window()
        if hasattr(mw, "open_sales_from_quotation"):
            mw.open_sales_from_quotation(so_data)
        self.load_history()

    def delete_sales_order(self, so_id):
        if not self._check_perm("delete"):
            return
        session = Session()
        try:
            so = session.query(SalesOrderMaster).get(so_id)
            if so:
                if so.status == "Converted":
                    QMessageBox.warning(self, "Blocked", "Converted Sales Orders cannot be deleted.")
                    return
                no = so.so_number
                session.delete(so)
                record_audit_log(session, "DELETE_SALES_ORDER", "SalesOrderMaster", entity_id=so_id, summary=f"Deleted Sales Order {no}")
                session.commit()
                self.load_history()
        finally:
            session.close()
