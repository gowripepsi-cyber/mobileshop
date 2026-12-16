"""Physical Stock Audit, Inventory Adjustments & Serial/IMEI Unit Pool Management."""

import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QLineEdit, QComboBox, QDoubleSpinBox, QDateEdit, QTableWidget,
    QTableWidgetItem, QHeaderView, QTabWidget, QMessageBox, QFrame
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor
from sqlalchemy.orm import joinedload

from database import (
    Session, generate_next_adjustment_number, validate_period_open,
    record_audit_log, get_location_stock, adjust_godown_stock
)
from models import StockAdjustment, StockAdjustmentItem, Product, ProductSerial, ProductBatch, Godown
from utils.formatters import format_inr
from utils.accounting import post_stock_adjustment_voucher
from utils.permissions import has_permission


class StockAdjustmentView(QWidget):
    """Physical Stock Count Reconciliation & Tracked Serial Pool."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.adj_items = []
        self.products_cache = {}
        self.init_ui()
        self.refresh_data()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        hdr = QLabel("Stock Audit, Physical Adjustments & Serial Pool")
        hdr.setStyleSheet("font-size: 18px; font-weight: bold; color: #0f172a;")
        layout.addWidget(hdr)

        self.tabs = QTabWidget()
        self.audit_tab = QWidget()
        self.history_tab = QWidget()
        self.serials_tab = QWidget()
        self.batches_tab = QWidget()
        self.setup_audit_tab()
        self.setup_history_tab()
        self.setup_serials_tab()
        self.setup_batches_tab()

        self.tabs.addTab(self.audit_tab, "New Stock Adjustment")
        self.tabs.addTab(self.history_tab, "Adjustment History")
        self.tabs.addTab(self.serials_tab, "Serial / IMEI Pool")
        self.tabs.addTab(self.batches_tab, "Batch && Expiry Tracker")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs, 1)

    def setup_audit_tab(self):
        layout = QVBoxLayout(self.audit_tab)
        layout.setSpacing(10)

        card = QFrame()
        card.setProperty("class", "CardFrame")
        grid = QGridLayout(card)
        grid.setSpacing(10)

        self.adj_no_input = QLineEdit()
        self.date_input = QDateEdit(QDate.currentDate())
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        self.godown_combo = QComboBox()
        self.godown_combo.currentIndexChanged.connect(self._on_product_changed)
        self.reason_combo = QComboBox()
        self.reason_combo.addItems(["Audit Variance", "Damage", "Theft/Loss", "Expiry", "Opening Correction"])
        self.notes_input = QLineEdit()
        self.notes_input.setPlaceholderText("Audit notes, bin card remarks...")

        grid.addWidget(QLabel("Adjustment No *:"), 0, 0)
        grid.addWidget(self.adj_no_input, 0, 1)
        grid.addWidget(QLabel("Date:"), 0, 2)
        grid.addWidget(self.date_input, 0, 3)
        grid.addWidget(QLabel("Location:"), 0, 4)
        grid.addWidget(self.godown_combo, 0, 5)
        grid.addWidget(QLabel("Reason:"), 1, 0)
        grid.addWidget(self.reason_combo, 1, 1)
        grid.addWidget(QLabel("Notes:"), 1, 2)
        grid.addWidget(self.notes_input, 1, 3, 1, 3)
        layout.addWidget(card)

        bar_card = QFrame()
        bar_card.setProperty("class", "CardFrame")
        bar = QHBoxLayout(bar_card)
        self.product_combo = QComboBox()
        self.product_combo.setEditable(True)
        self.product_combo.currentIndexChanged.connect(self._on_product_changed)
        self.sys_qty_lbl = QLabel("System Qty: 0")
        self.sys_qty_lbl.setStyleSheet("font-weight: bold; color: #334155;")
        self.phys_qty_input = QDoubleSpinBox()
        self.phys_qty_input.setRange(0, 9999999)
        self.phys_qty_input.setDecimals(2)
        self.phys_qty_input.setFixedWidth(110)
        add_btn = QPushButton("Add Variance Line")
        add_btn.setProperty("class", "btn-warning")
        add_btn.clicked.connect(self.add_line)

        bar.addWidget(QLabel("Product:"))
        bar.addWidget(self.product_combo, 1)
        bar.addWidget(self.sys_qty_lbl)
        bar.addWidget(QLabel("Physical Count:"))
        bar.addWidget(self.phys_qty_input)
        bar.addWidget(add_btn)
        layout.addWidget(bar_card)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Product", "System Qty", "Physical Qty", "Variance", "Unit Cost (₹)", "Value Delta (₹)"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table, 1)

        bot = QHBoxLayout()
        self.delta_lbl = QLabel("Net Inventory Valuation Delta: ₹0.00")
        self.delta_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #0f172a;")
        bot.addWidget(self.delta_lbl)
        bot.addStretch()

        clear_btn = QPushButton("Clear")
        clear_btn.setProperty("class", "btn-secondary")
        clear_btn.clicked.connect(self.clear_form)
        self.save_btn = QPushButton("Post Stock Adjustment")
        self.save_btn.setProperty("class", "btn-success")
        self.save_btn.clicked.connect(self.save_adjustment)
        bot.addWidget(clear_btn)
        bot.addWidget(self.save_btn)
        layout.addLayout(bot)

    def setup_history_tab(self):
        layout = QVBoxLayout(self.history_tab)
        self.history_table = QTableWidget(0, 6)
        self.history_table.setHorizontalHeaderLabels(["Adjustment No", "Date", "Reason", "Godown", "Value Delta (₹)", "Notes"])
        self.history_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.history_table.verticalHeader().setVisible(False)
        layout.addWidget(self.history_table, 1)

    def setup_serials_tab(self):
        layout = QVBoxLayout(self.serials_tab)
        bar = QHBoxLayout()
        self.ser_search = QLineEdit()
        self.ser_search.setPlaceholderText("Search by serial / IMEI or product...")
        self.ser_search.textChanged.connect(self.load_serials)
        self.ser_status_cb = QComboBox()
        self.ser_status_cb.addItems(["All", "InStock", "Sold", "Returned", "Defective"])
        self.ser_status_cb.currentTextChanged.connect(self.load_serials)
        btn_def = QPushButton("Mark Selected Defective")
        btn_def.setProperty("class", "btn-danger")
        btn_def.clicked.connect(lambda: self._update_selected_serial("Defective"))
        btn_ok = QPushButton("Mark Selected InStock")
        btn_ok.setProperty("class", "btn-success")
        btn_ok.clicked.connect(lambda: self._update_selected_serial("InStock"))

        bar.addWidget(self.ser_search, 1)
        bar.addWidget(self.ser_status_cb)
        bar.addWidget(btn_ok)
        bar.addWidget(btn_def)
        layout.addLayout(bar)

        self.serials_table = QTableWidget(0, 6)
        self.serials_table.setHorizontalHeaderLabels(["Serial / IMEI", "Product", "Status", "Purchase ID", "Sales ID", "Godown ID"])
        self.serials_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.serials_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.serials_table.verticalHeader().setVisible(False)
        layout.addWidget(self.serials_table, 1)

    def _on_tab_changed(self, idx):
        if idx == 1:
            self.load_history()
        elif idx == 2:
            self.load_serials()
        elif idx == 3:
            self.load_batches()

    def setup_batches_tab(self):
        layout = QVBoxLayout(self.batches_tab)
        layout.setSpacing(10)

        # Add New Batch Bar
        add_card = QFrame()
        add_card.setProperty("class", "CardFrame")
        ab = QHBoxLayout(add_card)
        ab.setSpacing(6)
        self.batch_prod_combo = QComboBox()
        self.batch_prod_combo.setEditable(True)
        self.batch_no_input = QLineEdit()
        self.batch_no_input.setPlaceholderText("Batch #")
        self.batch_no_input.setFixedWidth(110)
        self.batch_exp_input = QDateEdit(QDate.currentDate().addMonths(6))
        self.batch_exp_input.setCalendarPopup(True)
        self.batch_exp_input.setDisplayFormat("yyyy-MM-dd")
        self.batch_qty_input = QDoubleSpinBox()
        self.batch_qty_input.setRange(0.01, 999999)
        self.batch_qty_input.setValue(1.0)
        self.batch_cost_input = QDoubleSpinBox()
        self.batch_cost_input.setRange(0, 9999999)
        self.batch_cost_input.setDecimals(2)
        btn_add_b = QPushButton("+ Add Batch")
        btn_add_b.setProperty("class", "btn-success")
        btn_add_b.clicked.connect(self.add_batch)

        ab.addWidget(QLabel("Product:"))
        ab.addWidget(self.batch_prod_combo, 2)
        ab.addWidget(QLabel("Batch:"))
        ab.addWidget(self.batch_no_input)
        ab.addWidget(QLabel("Expiry:"))
        ab.addWidget(self.batch_exp_input)
        ab.addWidget(QLabel("Qty:"))
        ab.addWidget(self.batch_qty_input)
        ab.addWidget(QLabel("Cost:"))
        ab.addWidget(self.batch_cost_input)
        ab.addWidget(btn_add_b)
        layout.addWidget(add_card)

        # Filter Bar
        fb = QHBoxLayout()
        self.batch_search = QLineEdit()
        self.batch_search.setPlaceholderText("Search batch number or product...")
        self.batch_search.textChanged.connect(self.load_batches)
        self.batch_filter_cb = QComboBox()
        self.batch_filter_cb.addItems(["All Batches", "Expiring <=30 Days", "Expired Only"])
        self.batch_filter_cb.currentIndexChanged.connect(self.load_batches)
        self.batch_alert_lbl = QLabel("Expiring/Expired: 0")
        self.batch_alert_lbl.setStyleSheet("font-weight: 700; color: #dc2626;")
        fb.addWidget(self.batch_search, 1)
        fb.addWidget(self.batch_filter_cb)
        fb.addWidget(self.batch_alert_lbl)
        layout.addLayout(fb)

        self.batches_table = QTableWidget(0, 8)
        self.batches_table.setHorizontalHeaderLabels([
            "Batch #", "Product", "Godown", "Expiry Date", "Status", "Qty", "Unit Cost (₹)", "Action"
        ])
        self.batches_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.batches_table.verticalHeader().setVisible(False)
        layout.addWidget(self.batches_table, 1)

    def _check_perm(self, action):
        mw = self.window()
        udata = getattr(mw, "user_data", None)
        if udata and not has_permission(udata, "stock_adjustment", action):
            QMessageBox.warning(self, "Access Denied", f"You do not have permission to {action} Stock Audit/Batches.")
            return False
        return True

    def add_batch(self):
        if not self._check_perm("add"):
            return
        pid = self.batch_prod_combo.currentData()
        bno = self.batch_no_input.text().strip()
        if not pid or not bno:
            QMessageBox.warning(self, "Validation", "Product and Batch # are required.")
            return
        session = Session()
        try:
            pb = ProductBatch(
                product_id=pid,
                batch_no=bno,
                expiry_date=self.batch_exp_input.date().toPython(),
                godown_id=self.godown_combo.currentData() if hasattr(self, "godown_combo") else None,
                qty=float(self.batch_qty_input.value()),
                unit_cost=float(self.batch_cost_input.value()),
            )
            session.add(pb)
            session.flush()
            record_audit_log(session, "CREATE_BATCH", "ProductBatch", entity_id=pb.id, summary=f"Batch {bno} (Qty {pb.qty})")
            session.commit()
            self.batch_no_input.clear()
            self.load_batches()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to add batch: {e}")
        finally:
            session.close()

    def load_batches(self):
        if not hasattr(self, "batches_table"):
            return
        q_txt = self.batch_search.text().strip().lower()
        mode = self.batch_filter_cb.currentText()
        today = datetime.date.today()
        soon = today + datetime.timedelta(days=30)
        session = Session()
        try:
            batches = session.query(ProductBatch).options(
                joinedload(ProductBatch.product), joinedload(ProductBatch.godown)
            ).order_by(ProductBatch.expiry_date.asc(), ProductBatch.id.desc()).all()

            alert_cnt = 0
            filtered = []
            for b in batches:
                exp = b.expiry_date
                is_exp = bool(exp and exp < today)
                is_soon = bool(exp and today <= exp <= soon)
                if is_exp or is_soon:
                    alert_cnt += 1
                if mode == "Expired Only" and not is_exp:
                    continue
                if mode == "Expiring <=30 Days" and not (is_exp or is_soon):
                    continue
                if q_txt:
                    pname = b.product.name.lower() if b.product else ""
                    if q_txt not in (b.batch_no or "").lower() and q_txt not in pname:
                        continue
                filtered.append((b, is_exp, is_soon))

            self.batch_alert_lbl.setText(f"Expiring/Expired: {alert_cnt}")
            self.batches_table.setRowCount(len(filtered))
            for i, (b, is_exp, is_soon) in enumerate(filtered):
                st_txt = "EXPIRED" if is_exp else ("EXPIRING SOON" if is_soon else "OK")
                st_col = "#dc2626" if is_exp else ("#b45309" if is_soon else "#15803d")
                self.batches_table.setItem(i, 0, QTableWidgetItem(b.batch_no))
                self.batches_table.setItem(i, 1, QTableWidgetItem(b.product.name if b.product else "-"))
                self.batches_table.setItem(i, 2, QTableWidgetItem(b.godown.name if b.godown else "Main Shop"))
                self.batches_table.setItem(i, 3, QTableWidgetItem(b.expiry_date.strftime("%Y-%m-%d") if b.expiry_date else "No Expiry"))
                st_it = QTableWidgetItem(st_txt)
                st_it.setForeground(QColor(st_col))
                self.batches_table.setItem(i, 4, st_it)
                self.batches_table.setItem(i, 5, QTableWidgetItem(f"{float(b.qty or 0.0):g}"))
                self.batches_table.setItem(i, 6, QTableWidgetItem(format_inr(b.unit_cost)))

                btn_del = QPushButton("Delete")
                btn_del.setProperty("class", "btn-danger")
                btn_del.clicked.connect(lambda _=False, bid=b.id: self.delete_batch(bid))
                self.batches_table.setCellWidget(i, 7, btn_del)
        finally:
            session.close()

    def delete_batch(self, bid):
        if not self._check_perm("add"):
            return
        session = Session()
        try:
            pb = session.query(ProductBatch).get(bid)
            if pb:
                bno = pb.batch_no
                session.delete(pb)
                record_audit_log(session, "DELETE_BATCH", "ProductBatch", entity_id=bid, summary=f"Deleted batch {bno}")
                session.commit()
                self.load_batches()
        finally:
            session.close()

    def refresh_data(self):
        session = Session()
        try:
            if not self.adj_no_input.text().strip():
                self.adj_no_input.setText(generate_next_adjustment_number(session))
            self.godown_combo.blockSignals(True)
            self.godown_combo.clear()
            self.godown_combo.addItem("Main Shop (Default)", None)
            for g in session.query(Godown).filter_by(is_active=True).order_by(Godown.name).all():
                self.godown_combo.addItem(g.name, g.id)
            self.godown_combo.blockSignals(False)

            self.product_combo.blockSignals(True)
            self.product_combo.clear()
            if hasattr(self, "batch_prod_combo"):
                self.batch_prod_combo.blockSignals(True)
                self.batch_prod_combo.clear()
            self.products_cache = {}
            for p in session.query(Product).order_by(Product.name).all():
                self.products_cache[p.id] = p
                self.product_combo.addItem(f"{p.name} ({p.brand or '-'})", p.id)
                if hasattr(self, "batch_prod_combo"):
                    self.batch_prod_combo.addItem(f"{p.name} ({p.brand or '-'})", p.id)
            self.product_combo.blockSignals(False)
            if hasattr(self, "batch_prod_combo"):
                self.batch_prod_combo.blockSignals(False)
            self._on_product_changed()
        finally:
            session.close()

    def _on_product_changed(self):
        pid = self.product_combo.currentData()
        gid = self.godown_combo.currentData()
        if not pid:
            return
        session = Session()
        try:
            sys_q = get_location_stock(session, gid, pid)
            self.sys_qty_lbl.setText(f"System Qty: {sys_q:g}")
            self.phys_qty_input.setValue(float(sys_q or 0.0))
        finally:
            session.close()

    def add_line(self):
        pid = self.product_combo.currentData()
        gid = self.godown_combo.currentData()
        if not pid:
            return
        session = Session()
        try:
            prod = session.query(Product).get(pid)
            sys_q = float(get_location_stock(session, gid, pid) or 0.0)
            phys_q = float(self.phys_qty_input.value())
            var_q = round(phys_q - sys_q, 4)
            uc = float(prod.purchase_price or 0.0) if prod else 0.0
            delta = round(var_q * uc, 2)
            self.adj_items.append({
                "product_id": pid,
                "name": prod.name if prod else "Item",
                "system_qty": sys_q,
                "physical_qty": phys_q,
                "variance_qty": var_q,
                "unit_cost": uc,
                "value_delta": delta,
            })
        finally:
            session.close()
        self.update_table()

    def update_table(self):
        self.table.setRowCount(len(self.adj_items))
        tot_delta = 0.0
        for i, it in enumerate(self.adj_items):
            tot_delta += it["value_delta"]
            self.table.setItem(i, 0, QTableWidgetItem(it["name"]))
            self.table.setItem(i, 1, QTableWidgetItem(f"{it['system_qty']:g}"))
            self.table.setItem(i, 2, QTableWidgetItem(f"{it['physical_qty']:g}"))
            self.table.setItem(i, 3, QTableWidgetItem(f"{it['variance_qty']:+g}"))
            self.table.setItem(i, 4, QTableWidgetItem(format_inr(it["unit_cost"])))
            self.table.setItem(i, 5, QTableWidgetItem(f"{it['value_delta']:+.2f}"))
        self.delta_lbl.setText(f"Net Inventory Valuation Delta: ₹{tot_delta:+.2f}")

    def clear_form(self):
        self.adj_items.clear()
        self.notes_input.clear()
        self.adj_no_input.clear()
        self.update_table()
        self.refresh_data()

    def save_adjustment(self):
        if not self._check_perm("add"):
            return
        adj_no = self.adj_no_input.text().strip()
        if not adj_no or not self.adj_items:
            QMessageBox.warning(self, "Validation", "Adjustment No and at least one line are required.")
            return
        adj_date = self.date_input.date().toPython()
        ok_p, msg_p = validate_period_open(adj_date)
        if not ok_p:
            QMessageBox.warning(self, "Period Locked", msg_p)
            return

        gid = self.godown_combo.currentData()
        reason = self.reason_combo.currentText()
        notes = self.notes_input.text().strip() or None
        tot_delta = round(sum(it["value_delta"] for it in self.adj_items), 2)
        tot_qty_delta = round(sum(it["variance_qty"] for it in self.adj_items), 4)

        session = Session()
        try:
            if session.query(StockAdjustment).filter_by(adjustment_number=adj_no).first():
                QMessageBox.warning(self, "Duplicate", f"Adjustment {adj_no} already exists.")
                return
            adj = StockAdjustment(
                adjustment_number=adj_no,
                date=adj_date,
                godown_id=gid,
                reason=reason,
                notes=notes,
                total_qty_delta=tot_qty_delta,
                total_value_delta=tot_delta,
            )
            session.add(adj)
            session.flush()

            for it in self.adj_items:
                session.add(StockAdjustmentItem(
                    adjustment_id=adj.id,
                    product_id=it["product_id"],
                    system_qty=it["system_qty"],
                    counted_qty=it["physical_qty"],
                    delta_qty=it["variance_qty"],
                    rate=it["unit_cost"],
                    value_delta=it["value_delta"],
                ))
                prod = session.query(Product).get(it["product_id"])
                if prod:
                    prod.stock_qty = max(0.0, float(prod.stock_qty or 0.0) + it["variance_qty"])
                if gid:
                    adjust_godown_stock(session, gid, it["product_id"], it["variance_qty"])

            post_stock_adjustment_voucher(session, adj)
            record_audit_log(session, "STOCK_ADJUSTMENT", "StockAdjustment", entity_id=adj.id, summary=f"{adj_no} ({reason}): Delta ₹{tot_delta:+.2f}")
            session.commit()
            QMessageBox.information(self, "Posted", f"Stock Adjustment {adj_no} posted and GL updated.")
            self.clear_form()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to post adjustment: {e}")
        finally:
            session.close()

    def load_history(self):
        session = Session()
        try:
            adjs = session.query(StockAdjustment).options(joinedload(StockAdjustment.godown)).order_by(StockAdjustment.id.desc()).limit(200).all()
            self.history_table.setRowCount(len(adjs))
            for i, a in enumerate(adjs):
                self.history_table.setItem(i, 0, QTableWidgetItem(a.adjustment_number))
                self.history_table.setItem(i, 1, QTableWidgetItem(a.date.strftime("%Y-%m-%d")))
                self.history_table.setItem(i, 2, QTableWidgetItem(a.reason))
                self.history_table.setItem(i, 3, QTableWidgetItem(a.godown.name if a.godown else "Main Shop"))
                self.history_table.setItem(i, 4, QTableWidgetItem(f"{a.total_value_delta:+.2f}"))
                self.history_table.setItem(i, 5, QTableWidgetItem(a.notes or "-"))
        finally:
            session.close()

    def load_serials(self):
        q_txt = self.ser_search.text().strip().lower()
        st = self.ser_status_cb.currentText()
        session = Session()
        try:
            q = session.query(ProductSerial).options(joinedload(ProductSerial.product))
            if st != "All":
                q = q.filter(ProductSerial.status == st)
            rows = q.order_by(ProductSerial.id.desc()).limit(300).all()
            if q_txt:
                rows = [r for r in rows if q_txt in (r.serial_no or "").lower() or (r.product and q_txt in (r.product.name or "").lower())]
            self.serials_table.setRowCount(len(rows))
            for i, s in enumerate(rows):
                it0 = QTableWidgetItem(s.serial_no)
                it0.setData(Qt.UserRole, s.id)
                self.serials_table.setItem(i, 0, it0)
                self.serials_table.setItem(i, 1, QTableWidgetItem(s.product.name if s.product else "-"))
                self.serials_table.setItem(i, 2, QTableWidgetItem(s.status))
                self.serials_table.setItem(i, 3, QTableWidgetItem(str(s.purchase_id or "-")))
                self.serials_table.setItem(i, 4, QTableWidgetItem(str(s.sales_id or "-")))
                self.serials_table.setItem(i, 5, QTableWidgetItem(str(s.godown_id or "Main")))
        finally:
            session.close()

    def _update_selected_serial(self, new_status):
        if not self._check_perm("add"):
            return
        row = self.serials_table.currentRow()
        if row < 0:
            return
        sid = self.serials_table.item(row, 0).data(Qt.UserRole)
        session = Session()
        try:
            ps = session.query(ProductSerial).get(sid)
            if ps:
                ps.status = new_status
                record_audit_log(session, "UPDATE_SERIAL_STATUS", "ProductSerial", entity_id=ps.id, summary=f"Serial {ps.serial_no} -> {new_status}")
                session.commit()
                self.load_serials()
        finally:
            session.close()
