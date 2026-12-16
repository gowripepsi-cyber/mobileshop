import datetime
import os
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, 
                             QTableWidgetItem, QHeaderView, QPushButton, QCheckBox, 
                             QMessageBox, QFileDialog, QTabWidget, QFrame, QFormLayout,
                             QComboBox, QDateEdit, QDoubleSpinBox, QDialog, QGridLayout,
                             QDialogButtonBox, QStackedWidget, QButtonGroup, QScrollArea,
                             QLineEdit, QAbstractItemView)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor
from utils.formatters import format_inr, calculate_gst_line, effective_sale_tax_mode
from database import Session
from sqlalchemy.orm import joinedload
from models import (
    Product, Customer, Supplier, BankAccount, SalesMaster, SalesItem,
    PurchaseMaster, PurchaseItem, ServiceJob, ServicePart, CashTransaction,
    BankTransaction, Payment, SalesReturnMaster, SalesReturnItem,
    PurchaseReturnMaster, PurchaseReturnItem, Godown, GodownStock,
    ExistingStockMaster, ExistingStockItem, GodownTransfer, GodownTransferItem,
    StockAdjustment, StockAdjustmentItem
)
from utils.unit_converter import format_product_stock

class _ReportsTabCompat:
    """Compatibility wrapper so external callers using reports_view.tabs.setCurrentIndex(...) keep working."""
    def __init__(self, reports_view):
        self._rv = reports_view

    def setCurrentIndex(self, index):
        self._rv.select_report(index)

    def currentIndex(self):
        return self._rv.report_stack.currentIndex()

    def count(self):
        return self._rv.report_stack.count()

    def widget(self, index):
        return self._rv.report_stack.widget(index)

    def indexOf(self, w):
        return self._rv.report_stack.indexOf(w)

    def setTabVisible(self, index, visible):
        btn = self._rv._nav_buttons.get(index)
        if btn is not None:
            btn.setVisible(visible)


class ReportsView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(16, 16, 16, 16)
        root_layout.setSpacing(14)

        # ------------------------------------------------------------------
        # LEFT SIDE: Categorized Report Directory Rail (No clipped tabs!)
        # ------------------------------------------------------------------
        nav_card = QFrame()
        nav_card.setFixedWidth(240)
        nav_card.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 14px;
            }
        """)
        nav_outer = QVBoxLayout(nav_card)
        nav_outer.setContentsMargins(10, 14, 10, 14)
        nav_outer.setSpacing(6)

        dir_hdr = QLabel("REPORT DIRECTORY")
        dir_hdr.setStyleSheet(
            "font-size: 11px; font-weight: 800; color: #64748b; "
            "letter-spacing: 0.8px; padding: 2px 8px 6px 8px; border: none; background: transparent;"
        )
        nav_outer.addWidget(dir_hdr)

        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav_scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        nav_inner = QWidget()
        nav_inner.setStyleSheet("background: transparent;")
        nav_layout = QVBoxLayout(nav_inner)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(2)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons = {}
        self._report_meta = {
            0: ("Cash & Bank Ledgers", "Real-time cash drawer & bank book transaction register"),
            1: ("Inventory Profitability", "FIFO item-level purchase vs sale margin analysis"),
            2: ("Export Data Reports", "Generate Excel exports for operational registers"),
            3: ("Customer Receivables", "Customer-wise open balances, invoice dues & statements"),
            4: ("Supplier Payables", "Supplier-wise pending purchase bills & settlement history"),
            5: ("GST Returns (GSTR-1, 2 & 3B)", "Slab tax liability, Credit/Debit note netting & GSTN JSON"),
            6: ("Accounting & Vouchers", "Double-entry Chart of Accounts & General Ledger journal"),
            7: ("Financial Statements", "Trial Balance, Trading & P&L, and Balance Sheet snapshot"),
            8: ("Receivables & Payables Ageing", "Overdue invoice ageing across 0-30, 31-60, 61-90 & 90+ days"),
            9: ("Audit Trail & Security Logs", "Chronological user activity & financial event audit log"),
            10: ("Stock Ledger (Movement Register)", "Chronological inward/outward stock movements with running quantity balance"),
        }

        groups = [
            ("TREASURY & OUTSTANDING", [
                (0, "Cash && Bank Ledgers"),
                (3, "Customer Receivables"),
                (4, "Supplier Payables"),
                (8, "Party Ageing (0-90+ d)"),
            ]),
            ("ACCOUNTING & TAX", [
                (7, "Financial Statements"),
                (6, "Accounting && Vouchers"),
                (5, "GST Returns (GSTR-1/2/3B)"),
                (9, "Audit Trail Logs"),
            ]),
            ("INVENTORY & EXPORTS", [
                (1, "Inventory Profitability"),
                (10, "Stock Ledger"),
                (2, "Export Data Reports"),
            ]),
        ]

        nav_btn_css = """
            QPushButton {
                text-align: left;
                padding: 7px 10px;
                border-radius: 8px;
                border: 1px solid transparent;
                background-color: transparent;
                color: #334155;
                font-size: 12.5px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #f1f5f9;
                color: #0f172a;
            }
            QPushButton:checked {
                background-color: #ecfdf5;
                color: #047857;
                border: 1px solid #a7f3d0;
                font-weight: 700;
            }
        """

        for grp_title, items in groups:
            g_lbl = QLabel(grp_title)
            g_lbl.setStyleSheet(
                "font-size: 10px; font-weight: 800; color: #94a3b8; "
                "letter-spacing: 0.6px; padding: 7px 8px 2px 8px; border: none; background: transparent;"
            )
            nav_layout.addWidget(g_lbl)
            for idx, label in items:
                btn = QPushButton(label)
                btn.setCheckable(True)
                btn.setCursor(Qt.PointingHandCursor)
                btn.setStyleSheet(nav_btn_css)
                btn.clicked.connect(lambda _=False, i=idx: self.select_report(i))
                self._nav_group.addButton(btn, idx)
                self._nav_buttons[idx] = btn
                nav_layout.addWidget(btn)

        nav_layout.addStretch()
        nav_scroll.setWidget(nav_inner)
        nav_outer.addWidget(nav_scroll, 1)
        root_layout.addWidget(nav_card)

        # ------------------------------------------------------------------
        # RIGHT SIDE: Header Banner + Stacked Report Views
        # ------------------------------------------------------------------
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(12)

        hdr_card = QFrame()
        hdr_card.setStyleSheet(
            "QFrame { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px; }"
        )
        hdr_l = QHBoxLayout(hdr_card)
        hdr_l.setContentsMargins(18, 12, 18, 12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.active_report_title = QLabel("Cash & Bank Ledgers")
        self.active_report_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #0f172a; border: none; background: transparent;")
        self.active_report_subtitle = QLabel("Real-time cash drawer & bank book transaction register")
        self.active_report_subtitle.setStyleSheet("font-size: 12px; color: #64748b; border: none; background: transparent;")
        title_col.addWidget(self.active_report_title)
        title_col.addWidget(self.active_report_subtitle)
        hdr_l.addLayout(title_col, 1)

        btn_refresh_active = QPushButton("Refresh Report")
        btn_refresh_active.setProperty("class", "btn-secondary")
        btn_refresh_active.setCursor(Qt.PointingHandCursor)
        btn_refresh_active.setFixedHeight(34)
        btn_refresh_active.clicked.connect(self._refresh_current_report)
        hdr_l.addWidget(btn_refresh_active)
        right_col.addWidget(hdr_card)

        # Report Views (keep exact 0..9 index ordering for compatibility!)
        self.report_stack = QStackedWidget()

        self.ledgers_tab = QWidget()
        self.setup_ledgers_tab()
        self.report_stack.addWidget(self.ledgers_tab)         # 0

        self.pl_tab = QWidget()
        self.setup_inventory_profit_tab()
        self.report_stack.addWidget(self.pl_tab)              # 1

        self.exports_tab = QWidget()
        self.setup_exports_tab()
        self.report_stack.addWidget(self.exports_tab)         # 2

        self.receivables_tab = QWidget()
        self.setup_receivables_tab()
        self.report_stack.addWidget(self.receivables_tab)     # 3

        self.payables_tab = QWidget()
        self.setup_payables_tab()
        self.report_stack.addWidget(self.payables_tab)        # 4

        self.gst_tab = QWidget()
        self.setup_gst_returns_tab()
        self.report_stack.addWidget(self.gst_tab)             # 5

        from ui.reports.accounting_tabs import (
            AccountingTab, FinancialStatementsTab, AgeingReportTab, AuditTrailTab
        )
        self.accounting_tab = AccountingTab()
        self.report_stack.addWidget(self.accounting_tab)      # 6

        self.fin_stmt_tab = FinancialStatementsTab()
        self.report_stack.addWidget(self.fin_stmt_tab)        # 7

        self.ageing_tab = AgeingReportTab()
        self.report_stack.addWidget(self.ageing_tab)          # 8

        self.audit_tab = AuditTrailTab()
        self.report_stack.addWidget(self.audit_tab)           # 9

        self.stock_ledger_tab = QWidget()
        self.setup_stock_ledger_tab()
        self.report_stack.addWidget(self.stock_ledger_tab)    # 10

        stack_frame = QFrame()
        stack_frame.setStyleSheet(
            "QFrame { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px; }"
        )
        sf_l = QVBoxLayout(stack_frame)
        sf_l.setContentsMargins(10, 10, 10, 10)
        sf_l.addWidget(self.report_stack)
        right_col.addWidget(stack_frame, 1)

        root_layout.addLayout(right_col, 1)

        # Compatibility shim for dashboard.py & tests (`reports_view.tabs`)
        self.tabs = _ReportsTabCompat(self)
        self.select_report(0)

    def select_report(self, index):
        if index < 0 or index >= self.report_stack.count():
            return
        self.report_stack.setCurrentIndex(index)
        if index in self._nav_buttons:
            self._nav_buttons[index].setChecked(True)
        title, sub = self._report_meta.get(index, ("Reports", ""))
        self.active_report_title.setText(title)
        self.active_report_subtitle.setText(sub)
        self._on_enterprise_tab_changed(index)

    def _refresh_current_report(self):
        idx = self.report_stack.currentIndex()
        if idx in (6, 7, 8, 9):
            self.report_stack.widget(idx).refresh_data()
        elif idx == 5:
            self.fetch_gst_data()
        elif idx == 10:
            self.refresh_stock_ledger()
        else:
            self.refresh_data()

    def _on_enterprise_tab_changed(self, idx):
        w = self.report_stack.widget(idx)
        if w in (self.accounting_tab, self.fin_stmt_tab, self.ageing_tab, self.audit_tab):
            w.refresh_data()
        elif idx == 10:
            self.refresh_stock_ledger()

    def _make_treasury_kpi(self, title, default_val, accent_color):
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background-color: #f8fafc; border: 1px solid #e2e8f0; "
            f"border-top: 3px solid {accent_color}; border-radius: 10px; }}"
        )
        vl = QVBoxLayout(card)
        vl.setContentsMargins(12, 9, 12, 9)
        vl.setSpacing(2)
        t_lbl = QLabel(title)
        t_lbl.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748b; border: none; background: transparent;")
        v_lbl = QLabel(default_val)
        v_lbl.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {accent_color}; border: none; background: transparent;")
        vl.addWidget(t_lbl)
        vl.addWidget(v_lbl)
        return card, v_lbl

    def setup_ledgers_tab(self):
        outer = QVBoxLayout(self.ledgers_tab)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(12)

        # 1. Executive KPI Strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        c1, self.cash_in_kpi = self._make_treasury_kpi("TOTAL CASH INFLOW", "₹0.00", "#16a34a")
        c2, self.cash_out_kpi = self._make_treasury_kpi("TOTAL CASH OUTFLOW", "₹0.00", "#dc2626")
        c3, self.cash_balance_lbl = self._make_treasury_kpi("CASH IN HAND BALANCE", "₹0.00", "#0f766e")
        c4, self.bank_balance_lbl = self._make_treasury_kpi("TOTAL BANK BALANCES", "₹0.00", "#2563eb")
        for c in (c1, c2, c3, c4):
            kpi_row.addWidget(c, 1)
        outer.addLayout(kpi_row)

        # 2. Search / Date Filter Strip
        f_row = QHBoxLayout()
        self.ledger_search_input = QLineEdit()
        self.ledger_search_input.setPlaceholderText("Filter ledger entries by description, bank name, or date...")
        self.ledger_search_input.setFixedHeight(36)
        self.ledger_search_input.textChanged.connect(self._filter_ledger_tables)
        f_row.addWidget(self.ledger_search_input, 1)

        self.ledger_date_chk = QCheckBox("Date Range:")
        self.ledger_date_chk.toggled.connect(self.refresh_data)
        f_row.addWidget(self.ledger_date_chk)
        self.ledger_from_date = QDateEdit(QDate.currentDate().addMonths(-1))
        self.ledger_from_date.setCalendarPopup(True)
        self.ledger_from_date.setDisplayFormat("yyyy-MM-dd")
        self.ledger_from_date.setFixedWidth(115)
        f_row.addWidget(self.ledger_from_date)
        f_row.addWidget(QLabel("to"))
        self.ledger_to_date = QDateEdit(QDate.currentDate())
        self.ledger_to_date.setCalendarPopup(True)
        self.ledger_to_date.setDisplayFormat("yyyy-MM-dd")
        self.ledger_to_date.setFixedWidth(115)
        f_row.addWidget(self.ledger_to_date)
        btn_apply_ld = QPushButton("Apply")
        btn_apply_ld.setProperty("class", "btn-secondary")
        btn_apply_ld.setFixedHeight(34)
        btn_apply_ld.clicked.connect(self.refresh_data)
        f_row.addWidget(btn_apply_ld)
        outer.addLayout(f_row)

        # 3. Split Cash & Bank Ledger Cards
        layout = QHBoxLayout()
        layout.setSpacing(14)

        # Left Column: Cash Book
        cash_frame = QFrame()
        cash_frame.setStyleSheet("QFrame { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; }")
        cash_layout = QVBoxLayout(cash_frame)
        cash_layout.setContentsMargins(12, 12, 12, 12)
        cash_layout.setSpacing(8)

        cash_hdr_row = QHBoxLayout()
        c_title = QLabel("Cash Book Ledger")
        c_title.setStyleSheet("font-size: 13.5px; font-weight: 800; color: #0f172a; border: none;")
        self.cash_count_lbl = QLabel("0 entries")
        self.cash_count_lbl.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748b; background: #f1f5f9; padding: 3px 9px; border-radius: 9px; border: none;")
        cash_hdr_row.addWidget(c_title)
        cash_hdr_row.addStretch()
        cash_hdr_row.addWidget(self.cash_count_lbl)
        cash_layout.addLayout(cash_hdr_row)

        self.cash_table = QTableWidget()
        self.cash_table.setColumnCount(3)
        self.cash_table.setHorizontalHeaderLabels(["Date", "Description / Particular", "Amount (₹)"])
        self.cash_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.cash_table.setColumnWidth(0, 92)
        self.cash_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.cash_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.cash_table.setColumnWidth(2, 115)
        self.cash_table.verticalHeader().setVisible(False)
        self.cash_table.verticalHeader().setDefaultSectionSize(34)
        self.cash_table.setAlternatingRowColors(True)
        self.cash_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cash_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        cash_layout.addWidget(self.cash_table, 1)
        layout.addWidget(cash_frame, 1)

        # Right Column: Bank Book
        bank_frame = QFrame()
        bank_frame.setStyleSheet("QFrame { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; }")
        bank_layout = QVBoxLayout(bank_frame)
        bank_layout.setContentsMargins(12, 12, 12, 12)
        bank_layout.setSpacing(8)

        bank_hdr_row = QHBoxLayout()
        b_title = QLabel("Bank Book Ledger")
        b_title.setStyleSheet("font-size: 13.5px; font-weight: 800; color: #0f172a; border: none;")
        self.bank_count_lbl = QLabel("0 entries")
        self.bank_count_lbl.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748b; background: #f1f5f9; padding: 3px 9px; border-radius: 9px; border: none;")
        bank_hdr_row.addWidget(b_title)
        bank_hdr_row.addStretch()
        bank_hdr_row.addWidget(self.bank_count_lbl)
        bank_layout.addLayout(bank_hdr_row)

        self.bank_table = QTableWidget()
        self.bank_table.setColumnCount(4)
        self.bank_table.setHorizontalHeaderLabels(["Date", "Bank Account", "Description / Particular", "Amount (₹)"])
        self.bank_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.bank_table.setColumnWidth(0, 92)
        self.bank_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.bank_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.bank_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.bank_table.setColumnWidth(3, 115)
        self.bank_table.verticalHeader().setVisible(False)
        self.bank_table.verticalHeader().setDefaultSectionSize(34)
        self.bank_table.setAlternatingRowColors(True)
        self.bank_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.bank_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        bank_layout.addWidget(self.bank_table, 1)
        layout.addWidget(bank_frame, 1)

        outer.addLayout(layout, 1)

    def _filter_ledger_tables(self):
        q = self.ledger_search_input.text().strip().lower() if hasattr(self, "ledger_search_input") else ""
        for tbl in (self.cash_table, self.bank_table):
            for r in range(tbl.rowCount()):
                row_txt = " ".join((tbl.item(r, c).text() if tbl.item(r, c) else "") for c in range(tbl.columnCount())).lower()
                tbl.setRowHidden(r, bool(q and q not in row_txt))

    def setup_inventory_profit_tab(self):
        from PySide6.QtWidgets import QGridLayout
        layout = QVBoxLayout(self.pl_tab)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(15)

        # 1. Filters panel
        filter_frame = QFrame()
        filter_frame.setProperty("class", "CardFrame")
        filter_layout = QVBoxLayout(filter_frame)
        filter_layout.setContentsMargins(15, 15, 15, 15)
        filter_layout.setSpacing(10)

        filter_title = QLabel("<b>Report Search Filters</b>")
        filter_title.setStyleSheet("font-size: 13px; font-weight: bold; color: #6366f1;")
        filter_layout.addWidget(filter_title)

        filters_grid = QHBoxLayout()
        filters_grid.setSpacing(10)

        # Date filter combo
        self.pl_date_filter_combo = QComboBox()
        self.pl_date_filter_combo.addItems(["All Time", "This Month", "This Year", "Custom Range"])
        self.pl_date_filter_combo.currentIndexChanged.connect(self.on_pl_date_filter_changed)
        
        # Custom dates
        self.pl_start_date = QDateEdit()
        self.pl_start_date.setCalendarPopup(True)
        self.pl_start_date.setDisplayFormat("yyyy-MM-dd")
        self.pl_start_date.setDate(datetime.date.today().replace(day=1))
        self.pl_start_date.dateChanged.connect(self.on_pl_custom_date_changed)
        
        self.pl_end_date = QDateEdit()
        self.pl_end_date.setCalendarPopup(True)
        self.pl_end_date.setDisplayFormat("yyyy-MM-dd")
        self.pl_end_date.setDate(datetime.date.today())
        self.pl_end_date.dateChanged.connect(self.on_pl_custom_date_changed)

        self.pl_start_label = QLabel("Start:")
        self.pl_end_label = QLabel("End:")
        
        # Hide custom date pickers initially
        self.pl_start_label.hide()
        self.pl_start_date.hide()
        self.pl_end_label.hide()
        self.pl_end_date.hide()

        # Category
        self.filter_category = QComboBox()
        self.filter_category.currentIndexChanged.connect(self.refresh_data)

        # Product
        self.filter_product = QComboBox()
        self.filter_product.currentIndexChanged.connect(self.refresh_data)

        # Supplier
        self.filter_supplier = QComboBox()
        self.filter_supplier.currentIndexChanged.connect(self.refresh_data)

        # Brand
        self.filter_brand = QComboBox()
        self.filter_brand.currentIndexChanged.connect(self.refresh_data)

        # Stock Status
        self.filter_stock_status = QComboBox()
        self.filter_stock_status.addItems(["All Items", "Sold Items Only", "Inhouse Stock Only"])
        self.filter_stock_status.currentIndexChanged.connect(self.refresh_data)

        # Interest Rate QDoubleSpinBox
        self.filter_interest_rate = QDoubleSpinBox()
        self.filter_interest_rate.setRange(0.0, 100.0)
        self.filter_interest_rate.setValue(18.0)
        self.filter_interest_rate.setSuffix(" %")
        self.filter_interest_rate.setDecimals(2)
        self.filter_interest_rate.valueChanged.connect(self.refresh_data)

        # Layout filters
        col1 = QVBoxLayout()
        col1.addWidget(QLabel("Date Range:"))
        col1.addWidget(self.pl_date_filter_combo)
        filters_grid.addLayout(col1, 2)

        self.custom_dates_layout = QHBoxLayout()
        self.custom_dates_layout.setSpacing(5)
        
        col_start = QVBoxLayout()
        col_start.addWidget(self.pl_start_label)
        col_start.addWidget(self.pl_start_date)
        
        col_end = QVBoxLayout()
        col_end.addWidget(self.pl_end_label)
        col_end.addWidget(self.pl_end_date)
        
        self.custom_dates_layout.addLayout(col_start)
        self.custom_dates_layout.addLayout(col_end)
        filters_grid.addLayout(self.custom_dates_layout, 2)

        col2 = QVBoxLayout()
        col2.addWidget(QLabel("Category:"))
        col2.addWidget(self.filter_category)
        filters_grid.addLayout(col2, 2)

        col3 = QVBoxLayout()
        col3.addWidget(QLabel("Product:"))
        col3.addWidget(self.filter_product)
        filters_grid.addLayout(col3, 2)

        col4 = QVBoxLayout()
        col4.addWidget(QLabel("Brand:"))
        col4.addWidget(self.filter_brand)
        filters_grid.addLayout(col4, 2)

        col5 = QVBoxLayout()
        col5.addWidget(QLabel("Supplier:"))
        col5.addWidget(self.filter_supplier)
        filters_grid.addLayout(col5, 2)

        col6 = QVBoxLayout()
        col6.addWidget(QLabel("Stock Status:"))
        col6.addWidget(self.filter_stock_status)
        filters_grid.addLayout(col6, 2)

        col7 = QVBoxLayout()
        col7.addWidget(QLabel("Interest Rate (p.a.):"))
        col7.addWidget(self.filter_interest_rate)
        filters_grid.addLayout(col7, 1.5)

        filter_layout.addLayout(filters_grid)
        layout.addWidget(filter_frame)

        # 2. Summary Dashboard & KPI Cards Panel
        summary_panel = QHBoxLayout()
        summary_panel.setSpacing(15)

        # Get active theme primary color
        try:
            from styles import get_theme_palette
            theme_primary = get_theme_palette().get("primary", "#8fd53b")
        except Exception:
            theme_primary = "#8fd53b"

        # KPI grid frame (clean transparent container holding individual dashboard metric cards)
        kpis_frame = QFrame()
        kpis_frame.setStyleSheet("background: transparent; border: none;")
        kpis_grid = QGridLayout(kpis_frame)
        kpis_grid.setContentsMargins(0, 0, 0, 0)
        kpis_grid.setSpacing(12)

        def make_kpi_widget(title_text, val_lbl, border_color="#3b82f6"):
            widget = QFrame()
            widget.setStyleSheet(f"""
                QFrame {{
                    background-color: #ffffff;
                    border: 1.5px solid #e2e8f0;
                    border-left: 5px solid {border_color};
                    border-radius: 16px;
                }}
                QFrame:hover {{
                    background-color: #fbfdf9;
                    border: 1.5px solid {border_color};
                    border-left: 5px solid {border_color};
                }}
            """)
            w_layout = QVBoxLayout(widget)
            w_layout.setContentsMargins(16, 12, 16, 12)
            w_layout.setSpacing(4)
            t_lbl = QLabel(title_text)
            t_lbl.setStyleSheet("color: #64748b; font-size: 11px; font-weight: bold; text-transform: uppercase; border: none; background: transparent;")
            val_lbl.setStyleSheet("color: #0f172a; font-size: 20px; font-weight: 800; border: none; background: transparent;")
            val_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            w_layout.addWidget(t_lbl)
            w_layout.addWidget(val_lbl)
            return widget

        self.kpi_purchase_val = QLabel("₹0.00")
        self.kpi_sales_val = QLabel("₹0.00")
        self.kpi_gross_profit = QLabel("₹0.00")
        self.kpi_interest_cost = QLabel("₹0.00")
        self.kpi_net_profit = QLabel("₹0.00")
        self.kpi_avg_days = QLabel("0 Days")

        kpis_grid.addWidget(make_kpi_widget("Total Purchase Value", self.kpi_purchase_val, "#6366f1"), 0, 0)
        kpis_grid.addWidget(make_kpi_widget("Total Sales Value", self.kpi_sales_val, "#06b6d4"), 0, 1)
        kpis_grid.addWidget(make_kpi_widget("Total Gross Profit", self.kpi_gross_profit, theme_primary), 0, 2)
        kpis_grid.addWidget(make_kpi_widget("Total Interest Cost", self.kpi_interest_cost, "#ef4444"), 1, 0)
        kpis_grid.addWidget(make_kpi_widget("Total Net Profit", self.kpi_net_profit, "#8b5cf6"), 1, 1)
        kpis_grid.addWidget(make_kpi_widget("Average Days in Stock", self.kpi_avg_days, "#3b82f6"), 1, 2)

        summary_panel.addWidget(kpis_frame, 2)

        # Fast/Slow Moving Panel
        moving_frame = QFrame()
        moving_frame.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1.5px solid #e2e8f0;
                border-radius: 16px;
            }
        """)
        moving_layout = QHBoxLayout(moving_frame)
        moving_layout.setContentsMargins(16, 14, 16, 14)
        moving_layout.setSpacing(15)

        fast_col = QVBoxLayout()
        fast_title = QLabel("<b>Fast Moving (Top 3)</b>")
        fast_title.setStyleSheet(f"color: {theme_primary}; font-weight: bold; font-size: 11px; text-transform: uppercase; border: none; background: transparent;")
        self.fast_moving_list = QLabel("No sales records.")
        self.fast_moving_list.setStyleSheet("color: #334155; font-size: 11px; line-height: 1.4; border: none; background: transparent;")
        self.fast_moving_list.setWordWrap(True)
        fast_col.addWidget(fast_title)
        fast_col.addWidget(self.fast_moving_list)
        fast_col.addStretch()

        # Vertical separator between fast and slow moving
        moving_sep = QFrame()
        moving_sep.setFrameShape(QFrame.VLine)
        moving_sep.setFrameShadow(QFrame.Plain)
        moving_sep.setStyleSheet("border: none; background-color: #e2e8f0; max-width: 1px;")

        slow_col = QVBoxLayout()
        slow_title = QLabel("<b>Slow Moving (Top 3)</b>")
        slow_title.setStyleSheet("color: #ef4444; font-weight: bold; font-size: 11px; text-transform: uppercase; border: none; background: transparent;")
        self.slow_moving_list = QLabel("No stock records.")
        self.slow_moving_list.setStyleSheet("color: #334155; font-size: 11px; line-height: 1.4; border: none; background: transparent;")
        self.slow_moving_list.setWordWrap(True)
        slow_col.addWidget(slow_title)
        slow_col.addWidget(self.slow_moving_list)
        slow_col.addStretch()

        moving_layout.addLayout(fast_col, 1)
        moving_layout.addWidget(moving_sep)
        moving_layout.addLayout(slow_col, 1)

        summary_panel.addWidget(moving_frame, 1)
        layout.addLayout(summary_panel)

        # 3. Detailed Data Table (PDF Style statement layout)
        table_title = QLabel("<b>Detailed Inventory Holding & Profit Statement</b>")
        table_title.setStyleSheet("font-size: 13px; font-weight: bold; color: #0f172a; margin-top: 5px;")
        layout.addWidget(table_title)

        self.profit_table = QTableWidget()
        self.profit_table.setColumnCount(11)
        self.profit_table.setHorizontalHeaderLabels([
            "Code", "Name", "Purchase Date", "Sale Date", 
            "Days in Stock", "Qty", "Pur. Price (₹)", "Sale Price (₹)", 
            "Gross Profit (₹)", "Interest Cost (₹)", "Net Profit (₹)"
        ])
        self.profit_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.profit_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.profit_table.verticalHeader().setVisible(False)
        self.profit_table.cellDoubleClicked.connect(self.on_table_cell_double_clicked)
        layout.addWidget(self.profit_table)

        # 4. Action bar for exporting
        action_bar = QHBoxLayout()
        action_bar.setSpacing(15)

        self.btn_export_pdf = QPushButton("Export to PDF Report")
        self.btn_export_pdf.setProperty("class", "btn-action-view")
        self.btn_export_pdf.setStyleSheet("font-size: 13px; padding: 8px 16px;")
        self.btn_export_pdf.clicked.connect(self.export_profitability_pdf)

        self.btn_export_excel = QPushButton("Export to Excel Sheet")
        self.btn_export_excel.setProperty("class", "btn-success")
        self.btn_export_excel.setStyleSheet("font-size: 13px; padding: 8px 16px;")
        self.btn_export_excel.clicked.connect(self.export_profitability_excel)

        self.btn_print_preview = QPushButton("Print Preview Report")
        self.btn_print_preview.setProperty("class", "btn-action-print")
        self.btn_print_preview.setStyleSheet("font-size: 13px; padding: 8px 16px;")
        self.btn_print_preview.clicked.connect(self.export_profitability_pdf)

        action_bar.addWidget(self.btn_export_pdf)
        action_bar.addWidget(self.btn_export_excel)
        action_bar.addWidget(self.btn_print_preview)
        action_bar.addStretch()

        layout.addLayout(action_bar)

    def on_pl_date_filter_changed(self, index):
        filter_text = self.pl_date_filter_combo.currentText()
        if filter_text == "Custom Range":
            self.pl_start_label.show()
            self.pl_start_date.show()
            self.pl_end_label.show()
            self.pl_end_date.show()
        else:
            self.pl_start_label.hide()
            self.pl_start_date.hide()
            self.pl_end_label.hide()
            self.pl_end_date.hide()
        
        self.refresh_data()

    def on_pl_custom_date_changed(self, qdate):
        self.refresh_data()

    def on_table_cell_double_clicked(self, row, column):
        item = self.profit_table.item(row, 0)
        if item:
            product_id = item.data(Qt.UserRole)
            if product_id:
                rate = self.filter_interest_rate.value()
                dlg = ProductDrillDownDialog(product_id, rate, self)
                dlg.exec()

    def populate_filter_dropdowns(self):
        session = Session()
        try:
            # Save current selections
            curr_cat = self.filter_category.currentText()
            curr_prod = self.filter_product.currentText()
            curr_supp = self.filter_supplier.currentText()
            curr_brand = self.filter_brand.currentText()
            
            # Block signals
            self.filter_category.blockSignals(True)
            self.filter_product.blockSignals(True)
            self.filter_supplier.blockSignals(True)
            self.filter_brand.blockSignals(True)
            
            # Populate Categories
            self.filter_category.clear()
            self.filter_category.addItem("-- All Categories --")
            from models import Category
            for c in session.query(Category).all():
                self.filter_category.addItem(c.name)
                
            # Populate Products
            self.filter_product.clear()
            self.filter_product.addItem("-- All Products --")
            for p in session.query(Product).order_by(Product.name.asc()).all():
                self.filter_product.addItem(p.name)
                
            # Populate Suppliers
            self.filter_supplier.clear()
            self.filter_supplier.addItem("-- All Suppliers --")
            for s in session.query(Supplier).order_by(Supplier.name.asc()).all():
                self.filter_supplier.addItem(s.name)
                
            # Populate Brands
            self.filter_brand.clear()
            self.filter_brand.addItem("-- All Brands --")
            brands = session.query(Product.brand).distinct().all()
            for b in brands:
                if b[0]:
                    self.filter_brand.addItem(b[0])
                    
            # Restore selections if valid
            idx = self.filter_category.findText(curr_cat)
            if idx >= 0: self.filter_category.setCurrentIndex(idx)
            
            idx = self.filter_product.findText(curr_prod)
            if idx >= 0: self.filter_product.setCurrentIndex(idx)
            
            idx = self.filter_supplier.findText(curr_supp)
            if idx >= 0: self.filter_supplier.setCurrentIndex(idx)
            
            idx = self.filter_brand.findText(curr_brand)
            if idx >= 0: self.filter_brand.setCurrentIndex(idx)
            
        except Exception as e:
            print(f"Error populating filters: {e}")
        finally:
            self.filter_category.blockSignals(False)
            self.filter_product.blockSignals(False)
            self.filter_supplier.blockSignals(False)
            self.filter_brand.blockSignals(False)
            session.close()

    def export_profitability_pdf(self):
        if not hasattr(self, 'profit_rows') or not self.profit_rows:
            QMessageBox.warning(self, "No Data", "There is no data to export.")
            return
            
        session = Session()
        try:
            from database import Setting
            s_name = session.query(Setting).filter_by(key='shop_name').first()
            s_contact = session.query(Setting).filter_by(key='shop_contact').first()
            s_address = session.query(Setting).filter_by(key='shop_address').first()
            s_gst = session.query(Setting).filter_by(key='shop_gst').first()
            
            shop_name = s_name.value if s_name else "SUN COMPUTERS,"
            shop_contact = s_contact.value if s_contact else "N/A"
            shop_address = s_address.value if s_address else "N/A"
            shop_gst = s_gst.value if s_gst else "N/A"
            
            report_data = {
                "shop_name": shop_name,
                "shop_contact": shop_contact,
                "shop_address": shop_address,
                "shop_gst": shop_gst,
                "date": datetime.date.today().strftime("%Y-%m-%d"),
                "date_range": self.pl_date_range_str,
                "total_purchase_value": self.tot_purchase_val,
                "total_sales_value": self.tot_sales_val,
                "total_gross_profit": self.tot_gross_profit,
                "total_interest_cost": self.tot_interest_cost,
                "total_net_profit": self.tot_net_profit,
                "avg_days": self.avg_days,
                "items": self.profit_rows
            }
            
            os.makedirs("statements", exist_ok=True)
            path = os.path.abspath("statements/inventory_profit_report.pdf")
            from utils.pdf_generator import generate_inventory_profit_pdf
            generate_inventory_profit_pdf(report_data, path)
            
            QMessageBox.information(self, "Success", f"Inventory Profitability Report PDF generated successfully at:\n{path}")
            try:
                os.startfile(path)
            except Exception as e:
                print(f"Could not open PDF: {e}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to generate PDF: {e}")
        finally:
            session.close()

    def export_profitability_excel(self):
        if not hasattr(self, 'profit_rows') or not self.profit_rows:
            QMessageBox.warning(self, "No Data", "There is no data to export.")
            return
            
        file_path, _ = QFileDialog.getSaveFileName(self, "Save Excel Report", "", "Excel Files (*.xlsx)")
        if file_path:
            try:
                data = []
                for row in self.profit_rows:
                    pdate = row["purchase_date"].strftime("%Y-%m-%d") if isinstance(row["purchase_date"], datetime.date) else str(row["purchase_date"])
                    sdate = row["sale_date"].strftime("%Y-%m-%d") if isinstance(row["sale_date"], datetime.date) else str(row["sale_date"])
                    data.append({
                        "Product Code": row["product_code"] or "N/A",
                        "Product Name": row["product_name"],
                        "Purchase Date": pdate,
                        "Sale Date": sdate,
                        "Days in Stock": row["days"],
                        "Qty": row["qty"],
                        "Purchase Price (INR)": row["purchase_price"],
                        "Sale Price (INR)": row["sale_price"],
                        "Gross Profit (INR)": row["gross_profit"],
                        "Interest Cost (INR)": row["interest_cost"],
                        "Net Profit (INR)": row["net_profit"]
                    })
                
                summary_data = {
                    "Metric": [
                        "Total Purchase Value", "Total Sales Value", "Total Gross Profit", 
                        "Total Interest Cost", "Total Net Profit", "Average Days in Stock"
                    ],
                    "Value": [
                        self.tot_purchase_val, self.tot_sales_val, self.tot_gross_profit, 
                        self.tot_interest_cost, self.tot_net_profit, self.avg_days
                    ]
                }
                
                import pandas as pd
                with pd.ExcelWriter(file_path, engine='openpyxl') as writer:
                    pd.DataFrame(data).to_excel(writer, sheet_name="Detailed Profit Analysis", index=False)
                    pd.DataFrame(summary_data).to_excel(writer, sheet_name="Summary Stats", index=False)
                
                QMessageBox.information(self, "Success", "Excel report exported successfully!")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to export Excel: {e}")

    def setup_exports_tab(self):
        layout = QVBoxLayout(self.exports_tab)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(20)

        export_frame = QFrame()
        export_frame.setProperty("class", "CardFrame")
        export_frame.setMaximumWidth(500)
        export_layout = QVBoxLayout(export_frame)
        export_layout.setContentsMargins(20, 20, 20, 20)
        export_layout.setSpacing(15)

        title = QLabel("Select Reports to Export to Excel")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a; margin-bottom: 10px;")
        export_layout.addWidget(title)

        self.chk_stock = QCheckBox("Current Stock Ledger")
        self.chk_sales = QCheckBox("Sales Invoice Registry")
        self.chk_purchases = QCheckBox("Purchase Ledger Registry")
        self.chk_services = QCheckBox("Repairs & Job Cards Status List")
        self.chk_receivables = QCheckBox("Customer Receivables (Outstanding)")
        self.chk_payables = QCheckBox("Supplier Payables (Outstanding)")

        # Set checked by default
        for chk in [self.chk_stock, self.chk_sales, self.chk_purchases, self.chk_services, self.chk_receivables, self.chk_payables]:
            chk.setChecked(True)
            export_layout.addWidget(chk)

        export_layout.addSpacing(10)

        self.export_btn = QPushButton("Export Selected to Excel Sheet")
        self.export_btn.setProperty("class", "btn-success")
        self.export_btn.setFixedHeight(40)
        self.export_btn.clicked.connect(self.run_excel_export)
        export_layout.addWidget(self.export_btn)

        layout.addWidget(export_frame, 0, Qt.AlignCenter)
        layout.addStretch()

    def refresh_data(self):
        session = Session()
        try:
            # 1. Populate Cash Ledger
            cash_q = session.query(CashTransaction)
            bank_q = session.query(BankTransaction)
            if hasattr(self, "ledger_date_chk") and self.ledger_date_chk.isChecked():
                lf = self.ledger_from_date.date().toPython()
                lt = self.ledger_to_date.date().toPython()
                cash_q = cash_q.filter(CashTransaction.date >= lf, CashTransaction.date <= lt)
                bank_q = bank_q.filter(BankTransaction.date >= lf, BankTransaction.date <= lt)
            cash_tx = cash_q.order_by(CashTransaction.date.desc(), CashTransaction.id.desc()).all()
            self.cash_table.setRowCount(len(cash_tx))
            total_cash_in = 0.0
            total_cash_out = 0.0
            in_color = QColor("#15803d")
            out_color = QColor("#dc2626")
            for i, tx in enumerate(cash_tx):
                self.cash_table.setItem(i, 0, QTableWidgetItem(tx.date.strftime("%Y-%m-%d")))
                self.cash_table.setItem(i, 1, QTableWidgetItem(tx.description))
                
                prefix = "+" if tx.transaction_type == 'in' else "-"
                amt_item = QTableWidgetItem(f"{prefix} ₹{format_inr(tx.amount)}")
                amt_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if tx.transaction_type == 'in':
                    amt_item.setForeground(in_color)
                    total_cash_in += tx.amount
                else:
                    amt_item.setForeground(out_color)
                    total_cash_out += tx.amount
                self.cash_table.setItem(i, 2, amt_item)
            
            cash_balance = total_cash_in - total_cash_out
            if hasattr(self, "cash_in_kpi"):
                self.cash_in_kpi.setText(f"₹{format_inr(total_cash_in)}")
            if hasattr(self, "cash_out_kpi"):
                self.cash_out_kpi.setText(f"₹{format_inr(total_cash_out)}")
            if hasattr(self, "cash_count_lbl"):
                self.cash_count_lbl.setText(f"{len(cash_tx)} entries")

            bal_color = "#15803d" if cash_balance >= 0 else "#dc2626"
            self.cash_balance_lbl.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {bal_color}; border: none; background: transparent;")
            self.cash_balance_lbl.setText(f"₹{format_inr(cash_balance)}")

            # 2. Populate Bank Ledger
            bank_tx = bank_q.order_by(BankTransaction.date.desc(), BankTransaction.id.desc()).all()
            self.bank_table.setRowCount(len(bank_tx))
            for i, tx in enumerate(bank_tx):
                self.bank_table.setItem(i, 0, QTableWidgetItem(tx.date.strftime("%Y-%m-%d")))
                self.bank_table.setItem(i, 1, QTableWidgetItem(tx.bank_account.bank_name if tx.bank_account else "Unknown Bank"))
                self.bank_table.setItem(i, 2, QTableWidgetItem(tx.description))
                
                prefix = "+" if tx.transaction_type == 'deposit' else "-"
                amt_item = QTableWidgetItem(f"{prefix} ₹{format_inr(tx.amount)}")
                amt_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if tx.transaction_type == 'deposit':
                    amt_item.setForeground(in_color)
                else:
                    amt_item.setForeground(out_color)
                self.bank_table.setItem(i, 3, amt_item)

            if hasattr(self, "bank_count_lbl"):
                self.bank_count_lbl.setText(f"{len(bank_tx)} entries")
            banks = session.query(BankAccount).all()
            total_bank_balance = sum(b.balance for b in banks)
            b_color = "#2563eb" if total_bank_balance >= 0 else "#dc2626"
            self.bank_balance_lbl.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {b_color}; border: none; background: transparent;")
            self.bank_balance_lbl.setText(f"₹{format_inr(total_bank_balance)}")
            if hasattr(self, "_filter_ledger_tables"):
                self._filter_ledger_tables()

            # 3. Populate Profitability Report
            if hasattr(self, 'pl_date_filter_combo'):
                # 3.1 Populate filter dropdowns if they are empty
                if self.filter_category.count() <= 1:
                    self.populate_filter_dropdowns()
                
                # Determine filters
                category_filter = self.filter_category.currentText()
                product_filter = self.filter_product.currentText()
                supplier_filter = self.filter_supplier.currentText()
                brand_filter = self.filter_brand.currentText()
                stock_status_filter = self.filter_stock_status.currentText()
                interest_rate = self.filter_interest_rate.value()

                # Determine date range
                start_date = None
                end_date = None
                filter_text = self.pl_date_filter_combo.currentText()
                today = datetime.date.today()
                
                if filter_text == "This Month":
                    start_date = today.replace(day=1)
                    import calendar
                    _, last_day = calendar.monthrange(today.year, today.month)
                    end_date = today.replace(day=last_day)
                elif filter_text == "This Year":
                    start_date = datetime.date(today.year, 1, 1)
                    end_date = datetime.date(today.year, 12, 31)
                elif filter_text == "Custom Range":
                    qstart = self.pl_start_date.date()
                    start_date = datetime.date(qstart.year(), qstart.month(), qstart.day())
                    qend = self.pl_end_date.date()
                    end_date = datetime.date(qend.year(), qend.month(), qend.day())

                # Set date range text for report
                if filter_text == "All Time":
                    self.pl_date_range_str = "All Time"
                elif filter_text == "Custom Range":
                    self.pl_date_range_str = f"{start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}"
                else:
                    self.pl_date_range_str = filter_text

                # Build products list based on category/product/brand filter
                prod_query = session.query(Product)
                if category_filter != "-- All Categories --":
                    prod_query = prod_query.filter(Product.category == category_filter)
                if product_filter != "-- All Products --":
                    prod_query = prod_query.filter(Product.name == product_filter)
                if brand_filter != "-- All Brands --":
                    prod_query = prod_query.filter(Product.brand == brand_filter)
                products = prod_query.all()

                all_analysis_rows = []
                for p in products:
                    # Fetch purchases
                    purchases = session.query(
                        PurchaseItem.qty,
                        PurchaseItem.rate,
                        PurchaseMaster.date,
                        Supplier.name,
                        PurchaseMaster.id.label('purchase_id')
                    ).select_from(PurchaseItem).join(PurchaseMaster).join(Supplier).filter(PurchaseItem.product_id == p.id).order_by(PurchaseMaster.date.asc(), PurchaseItem.id.asc()).all()

                    purchase_returns = session.query(
                        PurchaseReturnItem.qty,
                        PurchaseReturnMaster.purchase_id
                    ).join(PurchaseReturnMaster).filter(PurchaseReturnItem.product_id == p.id).all()

                    pur_ret_map = {}
                    for pr in purchase_returns:
                        pur_ret_map[pr.purchase_id] = pur_ret_map.get(pr.purchase_id, 0) + pr.qty

                    pur_lots = []
                    for pur in purchases:
                        ret_qty = pur_ret_map.get(pur.purchase_id, 0)
                        available_qty = pur.qty
                        if ret_qty > 0:
                            deducted = min(available_qty, ret_qty)
                            available_qty -= deducted
                            pur_ret_map[pur.purchase_id] -= deducted
                        if available_qty > 0:
                            pur_lots.append({
                                "qty": available_qty,
                                "price": pur.rate,
                                "date": pur.date,
                                "supplier": pur.name,
                                "purchase_id": pur.purchase_id
                            })

                    # Fetch sales
                    sales = session.query(
                        SalesItem.qty,
                        SalesItem.rate,
                        SalesItem.discount,
                        SalesMaster.date,
                        SalesMaster.id.label('sales_id')
                    ).select_from(SalesItem).join(SalesMaster).filter(SalesItem.product_id == p.id).order_by(SalesMaster.date.asc(), SalesItem.id.asc()).all()

                    sales_returns = session.query(
                        SalesReturnItem.qty,
                        SalesReturnMaster.sales_id
                    ).join(SalesReturnMaster).filter(SalesReturnItem.product_id == p.id).all()

                    sales_ret_map = {}
                    for sr in sales_returns:
                        sales_ret_map[sr.sales_id] = sales_ret_map.get(sr.sales_id, 0) + sr.qty

                    sale_lots = []
                    for s in sales:
                        ret_qty = sales_ret_map.get(s.sales_id, 0)
                        available_qty = s.qty
                        if ret_qty > 0:
                            deducted = min(available_qty, ret_qty)
                            available_qty -= deducted
                            sales_ret_map[s.sales_id] -= deducted
                        if available_qty > 0:
                            net_rate = s.rate - (s.discount / s.qty) if s.qty > 0 else s.rate
                            sale_lots.append({
                                "qty": available_qty,
                                "price": net_rate,
                                "date": s.date,
                                "sales_id": s.sales_id
                            })

                    # FIFO Matching
                    matched_rows = []
                    pur_idx = 0
                    sale_idx = 0
                    for lot in pur_lots:
                        lot["remaining"] = lot["qty"]
                    for slot in sale_lots:
                        slot["remaining"] = slot["qty"]

                    while sale_idx < len(sale_lots):
                        slot = sale_lots[sale_idx]
                        if slot["remaining"] <= 0:
                            sale_idx += 1
                            continue
                        if pur_idx >= len(pur_lots):
                            qty_to_match = slot["remaining"]
                            matched_rows.append({
                                "product_code": p.product_code, "product_name": p.name, "product_id": p.id,
                                "brand": p.brand, "category": p.category, "purchase_date": slot["date"],
                                "sale_date": slot["date"], "days": 0, "qty": qty_to_match,
                                "purchase_price": p.purchase_price, "sale_price": slot["price"],
                                "supplier": "N/A", "status": "sold"
                            })
                            slot["remaining"] = 0
                            sale_idx += 1
                            continue

                        lot = pur_lots[pur_idx]
                        if lot["remaining"] <= 0:
                            pur_idx += 1
                            continue

                        qty_to_match = min(lot["remaining"], slot["remaining"])
                        days = (slot["date"] - lot["date"]).days
                        matched_rows.append({
                            "product_code": p.product_code, "product_name": p.name, "product_id": p.id,
                            "brand": p.brand, "category": p.category, "purchase_date": lot["date"],
                            "sale_date": slot["date"], "days": max(0, days), "qty": qty_to_match,
                            "purchase_price": lot["price"], "sale_price": slot["price"],
                            "supplier": lot["supplier"], "status": "sold"
                        })
                        lot["remaining"] -= qty_to_match
                        slot["remaining"] -= qty_to_match

                    for lot in pur_lots:
                        if lot["remaining"] > 0:
                            days = (today - lot["date"]).days
                            matched_rows.append({
                                "product_code": p.product_code, "product_name": p.name, "product_id": p.id,
                                "brand": p.brand, "category": p.category, "purchase_date": lot["date"],
                                "sale_date": "Inhouse Stock", "days": max(0, days), "qty": lot["remaining"],
                                "purchase_price": lot["price"], "sale_price": 0.0,
                                "supplier": lot["supplier"], "status": "unsold"
                            })

                    # Perform cost/profit calculations
                    for row in matched_rows:
                        q = row["qty"]
                        pur_price = row["purchase_price"]
                        sale_price = row["sale_price"]
                        d = row["days"]
                        
                        if row["status"] == "sold":
                            gp = (sale_price - pur_price) * q
                        else:
                            gp = 0.0
                            
                        interest = (pur_price * interest_rate * d) / 36500.0 * q
                        net = gp - interest
                        
                        row["gross_profit"] = gp
                        row["interest_cost"] = interest
                        row["net_profit"] = net
                        
                        all_analysis_rows.append(row)

                # Filter the rows based on remaining dropdown and date range filters
                self.profit_rows = []
                for row in all_analysis_rows:
                    if supplier_filter != "-- All Suppliers --" and row["supplier"] != supplier_filter:
                        continue
                    if stock_status_filter == "Sold Items Only" and row["status"] != "sold":
                        continue
                    if stock_status_filter in ["Inhouse Stock Only", "Unsold Items Only"] and row["status"] != "unsold":
                        continue

                    # Date filters
                    if row["status"] == "sold":
                        sdate = row["sale_date"]
                        if start_date and sdate < start_date:
                            continue
                        if end_date and sdate > end_date:
                            continue
                    else: # unsold
                        pdate = row["purchase_date"]
                        if start_date and pdate < start_date:
                            continue
                        if end_date and pdate > end_date:
                            continue

                    self.profit_rows.append(row)

                # Sort by purchase date descending to show latest purchases first
                self.profit_rows.sort(key=lambda x: x["purchase_date"], reverse=True)

                # Compute Summary KPIs
                self.tot_purchase_val = 0.0
                self.tot_sales_val = 0.0
                self.tot_gross_profit = 0.0
                self.tot_interest_cost = 0.0
                self.tot_net_profit = 0.0
                tot_days = 0
                tot_qty = 0

                for r in self.profit_rows:
                    q = r["qty"]
                    self.tot_purchase_val += r["purchase_price"] * q
                    self.tot_sales_val += r["sale_price"] * q
                    self.tot_gross_profit += r["gross_profit"]
                    self.tot_interest_cost += r["interest_cost"]
                    self.tot_net_profit += r["net_profit"]
                    tot_days += r["days"] * q
                    tot_qty += q

                self.avg_days = tot_days / tot_qty if tot_qty > 0 else 0.0

                # Set KPI labels text
                self.kpi_purchase_val.setText(f"₹{format_inr(self.tot_purchase_val)}")
                self.kpi_sales_val.setText(f"₹{format_inr(self.tot_sales_val)}")
                self.kpi_gross_profit.setText(f"₹{format_inr(self.tot_gross_profit)}")
                self.kpi_interest_cost.setText(f"₹{format_inr(self.tot_interest_cost)}")
                self.kpi_net_profit.setText(f"₹{format_inr(self.tot_net_profit)}")
                self.kpi_avg_days.setText(f"{self.avg_days:.1f} Days")

                # Compute Fast & Slow Moving top 3
                prod_stats = {}
                for r in self.profit_rows:
                    pid = r["product_id"]
                    if pid not in prod_stats:
                        prod_stats[pid] = {
                            "name": r["product_name"], "code": r["product_code"],
                            "sold_qty": 0, "sold_days": 0.0, "total_qty": 0, "total_days": 0.0
                        }
                    q = r["qty"]
                    d = r["days"]
                    prod_stats[pid]["total_qty"] += q
                    prod_stats[pid]["total_days"] += d * q
                    if r["status"] == "sold":
                        prod_stats[pid]["sold_qty"] += q
                        prod_stats[pid]["sold_days"] += d * q

                fast_list = []
                slow_list = []
                for stats in prod_stats.values():
                    name_desc = f"{stats['name']} [{stats['code']}]"
                    if stats["sold_qty"] > 0:
                        avg_sold = stats["sold_days"] / stats["sold_qty"]
                        fast_list.append((name_desc, avg_sold))
                    
                    avg_total = stats["total_days"] / stats["total_qty"] if stats["total_qty"] > 0 else 0.0
                    slow_list.append((name_desc, avg_total))

                fast_list.sort(key=lambda x: x[1]) # shortest first
                slow_list.sort(key=lambda x: x[1], reverse=True) # longest first

                fast_text = "\n".join([f"• {x[0]} ({x[1]:.1f} d)" for x in fast_list[:3]]) if fast_list else "No sales records."
                slow_text = "\n".join([f"• {x[0]} ({x[1]:.1f} d)" for x in slow_list[:3]]) if slow_list else "No stock records."

                self.fast_moving_list.setText(fast_text)
                self.slow_moving_list.setText(slow_text)

                # Populate main Detailed Table
                self.profit_table.setRowCount(len(self.profit_rows))
                for i, r in enumerate(self.profit_rows):
                    pdate_str = r["purchase_date"].strftime("%Y-%m-%d") if isinstance(r["purchase_date"], datetime.date) else str(r["purchase_date"])
                    sdate_str = r["sale_date"].strftime("%Y-%m-%d") if isinstance(r["sale_date"], datetime.date) else str(r["sale_date"])
                    
                    code_item = QTableWidgetItem(r["product_code"] or "N/A")
                    code_item.setData(Qt.UserRole, r["product_id"])
                    
                    self.profit_table.setItem(i, 0, code_item)
                    self.profit_table.setItem(i, 1, QTableWidgetItem(r["product_name"]))
                    self.profit_table.setItem(i, 2, QTableWidgetItem(pdate_str))
                    
                    sdate_item = QTableWidgetItem(sdate_str)
                    if r["status"] == "unsold":
                        sdate_item.setForeground(QColor("#2563eb"))
                        s_font = sdate_item.font()
                        s_font.setBold(True)
                        sdate_item.setFont(s_font)
                    self.profit_table.setItem(i, 3, sdate_item)
                    
                    self.profit_table.setItem(i, 4, QTableWidgetItem(str(r["days"])))
                    self.profit_table.setItem(i, 5, QTableWidgetItem(str(r["qty"])))
                    self.profit_table.setItem(i, 6, QTableWidgetItem(f"{r['purchase_price']:.2f}"))
                    self.profit_table.setItem(i, 7, QTableWidgetItem(f"{r['sale_price']:.2f}"))
                    self.profit_table.setItem(i, 8, QTableWidgetItem(f"{r['gross_profit']:.2f}"))
                    self.profit_table.setItem(i, 9, QTableWidgetItem(f"{r['interest_cost']:.2f}"))
                    
                    net_item = QTableWidgetItem(f"{r['net_profit']:.2f}")
                    if r["net_profit"] < 0:
                        net_item.setForeground(QColor("#ef4444"))
                    else:
                        net_item.setForeground(QColor("#8fd53b"))
                    self.profit_table.setItem(i, 10, net_item)

            # 4. Populate Customer Receivables List
            customers = session.query(Customer).filter(Customer.outstanding_balance != 0).all()
            self.receivables_table.setRowCount(len(customers))
            total_receivable = 0.0
            for i, c in enumerate(customers):
                name_item = QTableWidgetItem(c.name)
                name_item.setData(Qt.UserRole, c.id)
                self.receivables_table.setItem(i, 0, name_item)
                self.receivables_table.setItem(i, 1, QTableWidgetItem(c.mobile))
                self.receivables_table.setItem(i, 2, QTableWidgetItem(f"₹{format_inr(c.outstanding_balance)}"))
                total_receivable += c.outstanding_balance
            self.receivables_total_lbl.setText(f"Total: ₹{format_inr(total_receivable)}")

            # 5. Populate Supplier Payables List
            suppliers = session.query(Supplier).filter(Supplier.outstanding_balance != 0).all()
            self.payables_table.setRowCount(len(suppliers))
            total_payable = 0.0
            for i, s in enumerate(suppliers):
                name_item = QTableWidgetItem(s.name)
                name_item.setData(Qt.UserRole, s.id)
                self.payables_table.setItem(i, 0, name_item)
                self.payables_table.setItem(i, 1, QTableWidgetItem(s.mobile))
                self.payables_table.setItem(i, 2, QTableWidgetItem(f"₹{format_inr(s.outstanding_balance)}"))
                total_payable += s.outstanding_balance
            self.payables_total_lbl.setText(f"Total: ₹{format_inr(total_payable)}")

        except Exception as e:
            print(f"Error loading reports: {e}")
        finally:
            session.close()

    def run_excel_export(self):
        # Prompt for file save path
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Save Excel Report Suite", 
            os.path.abspath("ReportSuite.xlsx"), 
            "Excel Files (*.xlsx)"
        )
        if not file_path:
            return

        session = Session()
        try:
            import pandas as pd
            with pd.ExcelWriter(file_path, engine='openpyxl') as writer:
                # 1. Stock
                if self.chk_stock.isChecked():
                    prods = session.query(Product).all()
                    data = [{
                        "Product ID": p.id,
                        "Product Code": p.product_code or "N/A",
                        "Product Name": p.name,
                        "Brand": p.brand,
                        "Model": p.model,
                        "IMEI Number": p.imei or "N/A",
                        "Purchase Price (₹)": p.purchase_price,
                        "Selling Price (₹)": p.selling_price,
                        "Stock Qty": p.stock_qty,
                        "Total Value (₹)": p.stock_qty * p.purchase_price
                    } for p in prods]
                    pd.DataFrame(data).to_excel(writer, sheet_name="Current Stock", index=False)

                    # Godown Stock breakdown
                    godown_stocks = session.query(GodownStock).join(Godown).join(Product).all()
                    g_data = [{
                        "Godown Code": gs.godown.code,
                        "Godown Name": gs.godown.name,
                        "Product Code": gs.product.product_code or "N/A",
                        "Product Name": gs.product.name,
                        "Category": gs.product.category or "N/A",
                        "Unit": gs.product.unit or "Pcs",
                        "Stock in Godown": gs.stock_qty,
                        "Total Shop Stock": gs.product.stock_qty
                    } for gs in godown_stocks if gs.stock_qty > 0]
                    if g_data:
                        pd.DataFrame(g_data).to_excel(writer, sheet_name="Godown Stock Register", index=False)

                # 2. Sales
                if self.chk_sales.isChecked():
                    sales = session.query(SalesMaster).all()
                    data = [{
                        "Invoice Number": s.invoice_number,
                        "Date": s.date.strftime("%Y-%m-%d"),
                        "Customer Name": s.customer.name,
                        "Customer Contact": s.customer.mobile,
                        "Total Amount (₹)": s.total_amount,
                        "Paid Amount (₹)": s.paid_amount,
                        "Balance Outstanding (₹)": s.balance_receivable
                    } for s in sales]
                    pd.DataFrame(data).to_excel(writer, sheet_name="Sales Registry", index=False)

                    # Sales Returns
                    sr_masters = session.query(SalesReturnMaster).all()
                    sr_data = [{
                        "Return Number": sr.return_number,
                        "Date": sr.date.strftime("%Y-%m-%d"),
                        "Customer Name": sr.customer.name,
                        "Customer Contact": sr.customer.mobile,
                        "Total Amount (₹)": sr.total_amount,
                        "Refund Paid (₹)": sr.refund_amount,
                        "Balance Adjusted (₹)": sr.balance_deducted,
                        "Ref Invoice": sr.sales.invoice_number if sr.sales else "N/A"
                    } for sr in sr_masters]
                    pd.DataFrame(sr_data).to_excel(writer, sheet_name="Sales Returns", index=False)

                # 3. Purchases
                if self.chk_purchases.isChecked():
                    purchases = session.query(PurchaseMaster).all()
                    data = [{
                        "Invoice Number": p.invoice_number,
                        "Date": p.date.strftime("%Y-%m-%d"),
                        "Supplier Name": p.supplier.name,
                        "Supplier Contact": p.supplier.mobile,
                        "Total Amount (₹)": p.total_amount,
                        "Paid Amount (₹)": p.paid_amount,
                        "Balance Outstanding (₹)": p.balance_payable
                    } for p in purchases]
                    pd.DataFrame(data).to_excel(writer, sheet_name="Purchase Registry", index=False)

                    # Purchase Returns
                    pr_masters = session.query(PurchaseReturnMaster).all()
                    pr_data = [{
                        "Return Number": pr.return_number,
                        "Date": pr.date.strftime("%Y-%m-%d"),
                        "Supplier Name": pr.supplier.name,
                        "Supplier Contact": pr.supplier.mobile,
                        "Total Amount (₹)": pr.total_amount,
                        "Refund Received (₹)": pr.refund_received,
                        "Balance Adjusted (₹)": pr.balance_deducted,
                        "Ref Bill": pr.purchase.invoice_number if pr.purchase else "N/A"
                    } for pr in pr_masters]
                    pd.DataFrame(pr_data).to_excel(writer, sheet_name="Purchase Returns", index=False)

                # 4. Services
                if self.chk_services.isChecked():
                    jobs = session.query(ServiceJob).all()
                    data = [{
                        "Job Card #": j.job_number,
                        "Date Logged": j.created_at.strftime("%Y-%m-%d %H:%M"),
                        "Customer Name": j.customer_name,
                        "Contact Mobile": j.mobile,
                        "Device Detail": j.device_model,
                        "Device ID": j.imei or "-",
                        "Assigned Tech": j.technician or "-",
                        "Repair Status": j.status,
                        "Service Cost (₹)": j.service_charge,
                        "Total Billing (₹)": j.total_amount,
                        "Amount Paid (₹)": j.paid_amount,
                        "Remaining Balance (₹)": j.balance
                    } for j in jobs]
                    pd.DataFrame(data).to_excel(writer, sheet_name="Repair Jobs", index=False)

                # 5. Customer Outstanding
                if self.chk_receivables.isChecked():
                    custs = session.query(Customer).filter(Customer.outstanding_balance != 0).all()
                    data = [{
                        "Customer ID": c.id,
                        "Customer Name": c.name,
                        "Contact Number": c.mobile,
                        "Billing Address": c.address or "-",
                        "GSTIN": c.gst or "-",
                        "Receivables Balance (₹)": c.outstanding_balance
                    } for c in custs]
                    pd.DataFrame(data).to_excel(writer, sheet_name="Customer Receivables", index=False)

                # 6. Supplier Outstanding
                if self.chk_payables.isChecked():
                    supps = session.query(Supplier).filter(Supplier.outstanding_balance != 0).all()
                    data = [{
                        "Supplier ID": s.id,
                        "Supplier Name": s.name,
                        "Contact Number": s.mobile,
                        "Billing Address": s.address or "-",
                        "Payables Balance (₹)": s.outstanding_balance
                    } for s in supps]
                    pd.DataFrame(data).to_excel(writer, sheet_name="Supplier Payables", index=False)

            QMessageBox.information(self, "Success", f"Data exported successfully to:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to export data to Excel: {e}")
        finally:
            session.close()

    def setup_receivables_tab(self):
        main_layout = QHBoxLayout(self.receivables_tab)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(15)

        # Left Column: Party List
        left_frame = QFrame()
        left_frame.setProperty("class", "CardFrame")
        left_frame.setFixedWidth(350)
        left_layout = QVBoxLayout(left_frame)
        left_layout.setContentsMargins(12, 12, 12, 12)
        left_layout.setSpacing(10)
        
        left_layout.addWidget(QLabel("<b>Customer Outstanding Balances</b>"))
        
        self.receivables_table = QTableWidget()
        self.receivables_table.setColumnCount(3)
        self.receivables_table.setHorizontalHeaderLabels(["Customer", "Mobile", "Outstanding"])
        self.receivables_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.receivables_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.receivables_table.verticalHeader().setVisible(False)
        self.receivables_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.receivables_table.setSelectionMode(QTableWidget.SingleSelection)
        self.receivables_table.itemSelectionChanged.connect(self.load_customer_breakup)
        
        left_layout.addWidget(self.receivables_table)

        # Bottom controls for Left Frame: Total Receivable label & View/Print button
        left_bottom = QHBoxLayout()
        self.receivables_total_lbl = QLabel("Total: ₹0.00")
        self.receivables_total_lbl.setStyleSheet("font-size: 13px; font-weight: bold; color: #f59e0b;")
        left_bottom.addWidget(self.receivables_total_lbl)
        
        left_bottom.addStretch()
        
        self.c_view_statement_btn = QPushButton("View Statement")
        self.c_view_statement_btn.setEnabled(False)
        self.c_view_statement_btn.clicked.connect(self.view_customer_statement)
        self.c_view_statement_btn.setStyleSheet("padding: 5px 10px; font-size: 12px;")
        left_bottom.addWidget(self.c_view_statement_btn)

        self.c_print_all_btn = QPushButton("Print All")
        self.c_print_all_btn.clicked.connect(self.print_all_customer_outstanding)
        self.c_print_all_btn.setStyleSheet("padding: 5px 10px; font-size: 12px;")
        left_bottom.addWidget(self.c_print_all_btn)
        
        left_layout.addLayout(left_bottom)
        main_layout.addWidget(left_frame)

        # Right Column: Detailed Ledger Breakup
        right_frame = QFrame()
        right_frame.setProperty("class", "CardFrame")
        right_layout = QVBoxLayout(right_frame)
        right_layout.setContentsMargins(15, 15, 15, 15)
        right_layout.setSpacing(10)

        self.customer_breakup_lbl = QLabel("<b>Select a customer to view ledger breakup</b>")
        self.customer_breakup_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #6366f1;")
        right_layout.addWidget(self.customer_breakup_lbl)

        self.customer_breakup_table = QTableWidget()
        self.customer_breakup_table.setColumnCount(6)
        self.customer_breakup_table.setHorizontalHeaderLabels([
            "Date", "Ref / Type", "Description", "Debit (+) (₹)", "Credit (-) (₹)", "Balance (₹)"
        ])
        self.customer_breakup_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.customer_breakup_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        
        history_table_vertical_header = self.customer_breakup_table.verticalHeader()
        history_table_vertical_header.setVisible(False)
        history_table_vertical_header.setDefaultSectionSize(40)
        self.customer_breakup_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.customer_breakup_table.setSelectionMode(QTableWidget.NoSelection)
        self.customer_breakup_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.customer_breakup_table.cellClicked.connect(lambda row, col: self.on_breakup_cell_clicked(row, col, is_supplier=False))
        
        right_layout.addWidget(self.customer_breakup_table)

        bottom_layout = QHBoxLayout()
        self.customer_total_outstanding_lbl = QLabel("Net Outstanding: ₹0.00")
        self.customer_total_outstanding_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #f59e0b;")
        bottom_layout.addWidget(self.customer_total_outstanding_lbl)
        
        right_layout.addLayout(bottom_layout)

        main_layout.addWidget(right_frame)

    def setup_payables_tab(self):
        main_layout = QHBoxLayout(self.payables_tab)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(15)

        # Left Column: Party List
        left_frame = QFrame()
        left_frame.setProperty("class", "CardFrame")
        left_frame.setFixedWidth(350)
        left_layout = QVBoxLayout(left_frame)
        left_layout.setContentsMargins(12, 12, 12, 12)
        left_layout.setSpacing(10)
        
        left_layout.addWidget(QLabel("<b>Supplier Outstanding Balables</b>"))
        
        self.payables_table = QTableWidget()
        self.payables_table.setColumnCount(3)
        self.payables_table.setHorizontalHeaderLabels(["Supplier", "Mobile", "Payable"])
        self.payables_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.payables_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.payables_table.verticalHeader().setVisible(False)
        self.payables_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.payables_table.setSelectionMode(QTableWidget.SingleSelection)
        self.payables_table.itemSelectionChanged.connect(self.load_supplier_breakup)
        
        left_layout.addWidget(self.payables_table)

        # Bottom controls for Left Frame: Total Payable label & View/Print button
        left_bottom = QHBoxLayout()
        self.payables_total_lbl = QLabel("Total: ₹0.00")
        self.payables_total_lbl.setStyleSheet("font-size: 13px; font-weight: bold; color: #ef4444;")
        left_bottom.addWidget(self.payables_total_lbl)
        
        left_bottom.addStretch()
        
        self.s_view_statement_btn = QPushButton("View Statement")
        self.s_view_statement_btn.setEnabled(False)
        self.s_view_statement_btn.clicked.connect(self.view_supplier_statement)
        self.s_view_statement_btn.setStyleSheet("padding: 5px 10px; font-size: 12px;")
        left_bottom.addWidget(self.s_view_statement_btn)

        self.s_print_all_btn = QPushButton("Print All")
        self.s_print_all_btn.clicked.connect(self.print_all_supplier_outstanding)
        self.s_print_all_btn.setStyleSheet("padding: 5px 10px; font-size: 12px;")
        left_bottom.addWidget(self.s_print_all_btn)
        
        left_layout.addLayout(left_bottom)
        main_layout.addWidget(left_frame)

        # Right Column: Detailed Ledger Breakup
        right_frame = QFrame()
        right_frame.setProperty("class", "CardFrame")
        right_layout = QVBoxLayout(right_frame)
        right_layout.setContentsMargins(15, 15, 15, 15)
        right_layout.setSpacing(10)

        self.supplier_breakup_lbl = QLabel("<b>Select a supplier to view ledger breakup</b>")
        self.supplier_breakup_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #ef4444;")
        right_layout.addWidget(self.supplier_breakup_lbl)

        self.supplier_breakup_table = QTableWidget()
        self.supplier_breakup_table.setColumnCount(6)
        self.supplier_breakup_table.setHorizontalHeaderLabels([
            "Date", "Ref / Type", "Description", "Debit (-) (₹)", "Credit (+) (₹)", "Balance (₹)"
        ])
        self.supplier_breakup_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.supplier_breakup_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        
        supplier_table_vertical_header = self.supplier_breakup_table.verticalHeader()
        supplier_table_vertical_header.setVisible(False)
        supplier_table_vertical_header.setDefaultSectionSize(40)
        self.supplier_breakup_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.supplier_breakup_table.setSelectionMode(QTableWidget.NoSelection)
        self.supplier_breakup_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.supplier_breakup_table.cellClicked.connect(lambda row, col: self.on_breakup_cell_clicked(row, col, is_supplier=True))
        
        right_layout.addWidget(self.supplier_breakup_table)

        bottom_layout = QHBoxLayout()
        self.supplier_total_payable_lbl = QLabel("Net Payable: ₹0.00")
        self.supplier_total_payable_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #ef4444;")
        bottom_layout.addWidget(self.supplier_total_payable_lbl)
        
        right_layout.addLayout(bottom_layout)

        main_layout.addWidget(right_frame)

    def load_customer_breakup(self):
        selected = self.receivables_table.selectedItems()
        if not selected:
            self.customer_breakup_lbl.setText("<b>Select a customer to view ledger breakup</b>")
            self.customer_breakup_table.setRowCount(0)
            self.customer_total_outstanding_lbl.setText("Net Outstanding: ₹0.00")
            self.c_view_statement_btn.setEnabled(False)
            return

        row = selected[0].row()
        cust_id = self.receivables_table.item(row, 0).data(Qt.UserRole)
        cust_name = self.receivables_table.item(row, 0).text()

        self.customer_breakup_lbl.setText(f"<b>Ledger breakup for Customer: {cust_name}</b>")

        session = Session()
        try:
            customer = session.query(Customer).get(cust_id)
            if not customer:
                return

            transactions = []

            # 1. Sales Invoices (avoid double-counting tracked Payment rows)
            sales = session.query(SalesMaster).filter_by(customer_id=cust_id).all()
            for s in sales:
                tracked_sum = sum(float(tp.amount or 0.0) for tp in session.query(Payment).filter_by(sales_id=s.id).all())
                untracked_paid = round(max(0.0, float(s.paid_amount or 0.0) - tracked_sum), 2)
                transactions.append({
                    "date": s.date,
                    "ref": s.invoice_number,
                    "desc": "Sales Invoice Billing",
                    "debit": s.total_amount,
                    "credit": untracked_paid
                })

            # 2. Service Center repair jobs (linked by mobile number)
            jobs = session.query(ServiceJob).filter_by(mobile=customer.mobile).all()
            for j in jobs:
                j_date = j.created_at.date() if isinstance(j.created_at, datetime.datetime) else j.created_at
                has_tracked = session.query(Payment).filter_by(job_id=j.id).first() is not None
                credit_val = 0.0 if has_tracked else j.paid_amount
                transactions.append({
                    "date": j_date,
                    "ref": j.job_number,
                    "desc": f"Repair Svc: {j.device_model}",
                    "debit": j.total_amount,
                    "credit": credit_val
                })

            # 3. Custom payment collections (Payment Table)
            payments = session.query(Payment).filter_by(party_type='customer', party_id=cust_id).all()
            for p in payments:
                desc_text = p.remarks or "Payment Collection"
                if getattr(p, 'job_id', None):
                    j_rec = session.query(ServiceJob).get(p.job_id)
                    if j_rec:
                        desc_text = f"Payment for repair job {j_rec.job_number} ({j_rec.device_model})"
                        if p.remarks:
                            desc_text += f" - {p.remarks}"
                elif getattr(p, 'sales_id', None):
                    sal = session.query(SalesMaster).get(p.sales_id)
                    if sal:
                        desc_text = f"Collection against invoice {sal.invoice_number}"
                        if p.remarks:
                            desc_text += f" ({p.remarks})"
                transactions.append({
                    "date": p.date,
                    "ref": f"Receipt #{p.id}",
                    "desc": desc_text,
                    "debit": 0.0,
                    "credit": p.amount
                })

            # 4. Sales Returns
            returns = session.query(SalesReturnMaster).filter_by(customer_id=cust_id).all()
            for r in returns:
                desc_text = "Sales Return"
                if r.sales_id and r.sales:
                    desc_text += f" against invoice {r.sales.invoice_number}"
                transactions.append({
                    "date": r.date,
                    "ref": r.return_number,
                    "desc": desc_text,
                    "debit": r.refund_amount,
                    "credit": r.total_amount
                })

            # Sort chronologically by date
            transactions.sort(key=lambda x: x["date"])

            # Add Opening Balance/Untracked Legacy Balance if there's a discrepancy
            total_tx_balance = sum(tx["debit"] - tx["credit"] for tx in transactions)
            opening_balance = customer.outstanding_balance - total_tx_balance
            if abs(opening_balance) > 0.01:
                earliest_date = transactions[0]["date"] if transactions else datetime.date.today()
                if isinstance(earliest_date, datetime.datetime):
                    earliest_date = earliest_date.date()
                transactions.insert(0, {
                    "date": earliest_date,
                    "ref": "OPENING",
                    "desc": "Opening / Legacy Balance",
                    "debit": opening_balance if opening_balance > 0 else 0.0,
                    "credit": -opening_balance if opening_balance < 0 else 0.0
                })

            self.customer_breakup_table.setRowCount(len(transactions))
            running_balance = 0.0
            for i, tx in enumerate(transactions):
                running_balance += tx["debit"] - tx["credit"]
                
                self.customer_breakup_table.setItem(i, 0, QTableWidgetItem(tx["date"].strftime("%Y-%m-%d")))
                ref_item = QTableWidgetItem(tx["ref"])
                if tx["ref"] != "OPENING":
                    font = ref_item.font()
                    font.setUnderline(True)
                    ref_item.setFont(font)
                    ref_item.setForeground(QColor("#6366f1"))
                self.customer_breakup_table.setItem(i, 1, ref_item)
                self.customer_breakup_table.setItem(i, 2, QTableWidgetItem(tx["desc"]))
                
                deb_item = QTableWidgetItem(f"₹{format_inr(tx['debit'])}" if tx["debit"] > 0 else "-")
                if tx["debit"] > 0:
                    deb_item.setForeground(Qt.red)
                self.customer_breakup_table.setItem(i, 3, deb_item)

                cred_item = QTableWidgetItem(f"₹{format_inr(tx['credit'])}" if tx["credit"] > 0 else "-")
                if tx["credit"] > 0:
                    cred_item.setForeground(Qt.green)
                self.customer_breakup_table.setItem(i, 4, cred_item)

                bal_item = QTableWidgetItem(f"₹{format_inr(running_balance)}")
                self.customer_breakup_table.setItem(i, 5, bal_item)

            self.customer_total_outstanding_lbl.setText(f"Net Outstanding: ₹{format_inr(running_balance)}")
            self.c_view_statement_btn.setEnabled(True)

        except Exception as e:
            print(f"Error loading customer breakup: {e}")
        finally:
            session.close()

    def load_supplier_breakup(self):
        selected = self.payables_table.selectedItems()
        if not selected:
            self.supplier_breakup_lbl.setText("<b>Select a supplier to view ledger breakup</b>")
            self.supplier_breakup_table.setRowCount(0)
            self.supplier_total_payable_lbl.setText("Net Payable: ₹0.00")
            self.s_view_statement_btn.setEnabled(False)
            return

        row = selected[0].row()
        supp_id = self.payables_table.item(row, 0).data(Qt.UserRole)
        supp_name = self.payables_table.item(row, 0).text()

        self.supplier_breakup_lbl.setText(f"<b>Ledger breakup for Supplier: {supp_name}</b>")

        session = Session()
        try:
            supplier = session.query(Supplier).get(supp_id)
            if not supplier:
                return

            transactions = []

            # 1. Purchase Bills (avoid double-counting tracked Payment rows)
            purchases = session.query(PurchaseMaster).filter_by(supplier_id=supp_id).all()
            for p in purchases:
                tracked_sum = sum(float(tp.amount or 0.0) for tp in session.query(Payment).filter_by(purchase_id=p.id).all())
                untracked_paid = round(max(0.0, float(p.paid_amount or 0.0) - tracked_sum), 2)
                transactions.append({
                    "date": p.date,
                    "ref": p.invoice_number,
                    "desc": "Purchase Bill Billing",
                    "debit": untracked_paid,
                    "credit": p.total_amount
                })

            # 2. Custom supplier payments (Payment Table)
            payments = session.query(Payment).filter_by(party_type='supplier', party_id=supp_id).all()
            for p in payments:
                transactions.append({
                    "date": p.date,
                    "ref": f"Voucher #{p.id}",
                    "desc": p.remarks or "Supplier Payment",
                    "debit": p.amount,
                    "credit": 0.0
                })

            # 3. Purchase Returns
            returns = session.query(PurchaseReturnMaster).filter_by(supplier_id=supp_id).all()
            for r in returns:
                desc_text = "Purchase Return"
                if r.purchase_id and r.purchase:
                    desc_text += f" against bill {r.purchase.invoice_number}"
                transactions.append({
                    "date": r.date,
                    "ref": r.return_number,
                    "desc": desc_text,
                    "debit": r.total_amount,
                    "credit": r.refund_received
                })

            # Sort chronologically by date
            transactions.sort(key=lambda x: x["date"])

            # Add Opening Balance/Untracked Legacy Balance if there's a discrepancy
            total_tx_balance = sum(tx["credit"] - tx["debit"] for tx in transactions)
            opening_balance = supplier.outstanding_balance - total_tx_balance
            if abs(opening_balance) > 0.01:
                earliest_date = transactions[0]["date"] if transactions else datetime.date.today()
                if isinstance(earliest_date, datetime.datetime):
                    earliest_date = earliest_date.date()
                transactions.insert(0, {
                    "date": earliest_date,
                    "ref": "OPENING",
                    "desc": "Opening / Legacy Balance",
                    "debit": -opening_balance if opening_balance < 0 else 0.0,
                    "credit": opening_balance if opening_balance > 0 else 0.0
                })

            self.supplier_breakup_table.setRowCount(len(transactions))
            running_balance = 0.0
            for i, tx in enumerate(transactions):
                running_balance += tx["credit"] - tx["debit"]
                
                self.supplier_breakup_table.setItem(i, 0, QTableWidgetItem(tx["date"].strftime("%Y-%m-%d")))
                ref_item = QTableWidgetItem(tx["ref"])
                if tx["ref"] != "OPENING":
                    font = ref_item.font()
                    font.setUnderline(True)
                    ref_item.setFont(font)
                    ref_item.setForeground(QColor("#6366f1"))
                self.supplier_breakup_table.setItem(i, 1, ref_item)
                self.supplier_breakup_table.setItem(i, 2, QTableWidgetItem(tx["desc"]))
                
                deb_item = QTableWidgetItem(f"₹{format_inr(tx['debit'])}" if tx["debit"] > 0 else "-")
                if tx["debit"] > 0:
                    deb_item.setForeground(Qt.green)
                self.supplier_breakup_table.setItem(i, 3, deb_item)

                cred_item = QTableWidgetItem(f"₹{format_inr(tx['credit'])}" if tx["credit"] > 0 else "-")
                if tx["credit"] > 0:
                    cred_item.setForeground(Qt.red)
                self.supplier_breakup_table.setItem(i, 4, cred_item)

                bal_item = QTableWidgetItem(f"₹{format_inr(running_balance)}")
                self.supplier_breakup_table.setItem(i, 5, bal_item)

            self.supplier_total_payable_lbl.setText(f"Net Payable: ₹{format_inr(running_balance)}")
            self.s_view_statement_btn.setEnabled(True)

        except Exception as e:
            print(f"Error loading supplier breakup: {e}")
        finally:
            session.close()

    def on_breakup_cell_clicked(self, row, column, is_supplier=False):
        if column != 1:  # Only reference column (Ref / Type) is clickable
            return

        table = self.supplier_breakup_table if is_supplier else self.customer_breakup_table
        item = table.item(row, column)
        if not item:
            return

        ref_text = item.text().strip()
        if not ref_text or ref_text == "OPENING":
            return

        main_window = self.window()
        session = Session()
        try:
            if is_supplier:
                if ref_text.startswith("PR-"):
                    ret = session.query(PurchaseReturnMaster).filter_by(return_number=ref_text).first()
                    if ret and hasattr(main_window, 'purchase_view') and hasattr(main_window.purchase_view, 'return_history_tab'):
                        main_window.purchase_view.return_history_tab.view_details(ret.id)
                        return
                purchase = session.query(PurchaseMaster).filter_by(invoice_number=ref_text).first()
                if purchase and hasattr(main_window, 'purchase_view'):
                    main_window.purchase_view.view_purchase_details(purchase.id)
            else:
                if ref_text.startswith("SR-"):
                    ret = session.query(SalesReturnMaster).filter_by(return_number=ref_text).first()
                    if ret and hasattr(main_window, 'sales_view') and hasattr(main_window.sales_view, 'return_history_tab'):
                        main_window.sales_view.return_history_tab.view_details(ret.id)
                        return
                # 1. Check if it's a sales invoice
                sale = session.query(SalesMaster).filter_by(invoice_number=ref_text).first()
                if sale and hasattr(main_window, 'sales_view'):
                    main_window.sales_view.view_invoice_details(sale.id)
                    return

                # 2. Check if it's a repair job card
                job = session.query(ServiceJob).filter_by(job_number=ref_text).first()
                if job and hasattr(main_window, 'services_view'):
                    main_window.services_view.view_job_details(job.job_number)
                    return
        except Exception as e:
            print(f"Error opening reference details: {e}")
        finally:
            session.close()

    def view_customer_statement(self):
        selected = self.receivables_table.selectedItems()
        if not selected:
            return
        row = selected[0].row()
        cust_id = self.receivables_table.item(row, 0).data(Qt.UserRole)
        cust_name = self.receivables_table.item(row, 0).text()
        
        from ui.masters.ledger_dialog import LedgerBreakupDialog
        dlg = LedgerBreakupDialog(party_type='customer', party_id=cust_id, party_name=cust_name, parent=self)
        dlg.exec()

    def view_supplier_statement(self):
        selected = self.payables_table.selectedItems()
        if not selected:
            return
        row = selected[0].row()
        supp_id = self.payables_table.item(row, 0).data(Qt.UserRole)
        supp_name = self.payables_table.item(row, 0).text()
        
        from ui.masters.ledger_dialog import LedgerBreakupDialog
        dlg = LedgerBreakupDialog(party_type='supplier', party_id=supp_id, party_name=supp_name, parent=self)
        dlg.exec()

    def print_all_customer_outstanding(self):
        from database import Setting
        session = Session()
        try:
            s_name = session.query(Setting).filter_by(key='shop_name').first().value
            s_contact = session.query(Setting).filter_by(key='shop_contact').first().value
            s_address = session.query(Setting).filter_by(key='shop_address').first().value
            s_gst = session.query(Setting).filter_by(key='shop_gst').first().value

            customers = session.query(Customer).filter(Customer.outstanding_balance != 0).all()
            if not customers:
                QMessageBox.information(self, "No Outstanding", "There are no customer outstanding balances.")
                return

            items = []
            total_amount = 0.0
            for c in customers:
                items.append({
                    "name": c.name,
                    "mobile": c.mobile or "N/A",
                    "balance": c.outstanding_balance
                })
                total_amount += c.outstanding_balance

            report_data = {
                "shop_name": s_name,
                "shop_contact": s_contact,
                "shop_address": s_address,
                "shop_gst": s_gst,
                "date": datetime.date.today().strftime("%Y-%m-%d"),
                "party_type": 'customer',
                "items": items,
                "total_amount": total_amount
            }

            os.makedirs("statements", exist_ok=True)
            file_path = os.path.abspath("statements/all_customer_outstanding.pdf")

            from utils.pdf_generator import generate_outstanding_pdf
            generate_outstanding_pdf(report_data, file_path)

            try:
                os.startfile(file_path)
            except Exception as e:
                print(f"Could not auto-open PDF: {e}")

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to generate report: {e}")
        finally:
            session.close()

    def print_all_supplier_outstanding(self):
        from database import Setting
        session = Session()
        try:
            s_name = session.query(Setting).filter_by(key='shop_name').first().value
            s_contact = session.query(Setting).filter_by(key='shop_contact').first().value
            s_address = session.query(Setting).filter_by(key='shop_address').first().value
            s_gst = session.query(Setting).filter_by(key='shop_gst').first().value

            suppliers = session.query(Supplier).filter(Supplier.outstanding_balance != 0).all()
            if not suppliers:
                QMessageBox.information(self, "No Outstanding", "There are no supplier outstanding balances.")
                return

            items = []
            total_amount = 0.0
            for s in suppliers:
                items.append({
                    "name": s.name,
                    "mobile": s.mobile or "N/A",
                    "balance": s.outstanding_balance
                })
                total_amount += s.outstanding_balance

            report_data = {
                "shop_name": s_name,
                "shop_contact": s_contact,
                "shop_address": s_address,
                "shop_gst": s_gst,
                "date": datetime.date.today().strftime("%Y-%m-%d"),
                "party_type": 'supplier',
                "items": items,
                "total_amount": total_amount
            }

            os.makedirs("statements", exist_ok=True)
            file_path = os.path.abspath("statements/all_supplier_outstanding.pdf")

            from utils.pdf_generator import generate_outstanding_pdf
            generate_outstanding_pdf(report_data, file_path)

            try:
                os.startfile(file_path)
            except Exception as e:
                print(f"Could not auto-open PDF: {e}")

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to generate report: {e}")
        finally:
            session.close()

    def setup_gst_returns_tab(self):
        # Overall tab layout
        main_layout = QVBoxLayout(self.gst_tab)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(15)

        # 1. Filters layout
        filter_layout = QHBoxLayout()
        filter_layout.setSpacing(10)

        filter_layout.addWidget(QLabel("From Date:"))
        self.gst_from_date = QDateEdit()
        self.gst_from_date.setCalendarPopup(True)
        self.gst_from_date.setDate(QDate.currentDate().addMonths(-1))
        self.gst_from_date.setDisplayFormat("yyyy-MM-dd")
        filter_layout.addWidget(self.gst_from_date)

        filter_layout.addWidget(QLabel("To Date:"))
        self.gst_to_date = QDateEdit()
        self.gst_to_date.setCalendarPopup(True)
        self.gst_to_date.setDate(QDate.currentDate())
        self.gst_to_date.setDisplayFormat("yyyy-MM-dd")
        filter_layout.addWidget(self.gst_to_date)

        self.gst_fetch_btn = QPushButton("Fetch GST Data")
        self.gst_fetch_btn.clicked.connect(self.fetch_gst_data)
        self.gst_fetch_btn.setProperty("class", "btn-primary")
        filter_layout.addWidget(self.gst_fetch_btn)

        self.gst_export_btn = QPushButton("Export GSTR Excel")
        self.gst_export_btn.clicked.connect(self.export_gst_excel)
        self.gst_export_btn.setProperty("class", "btn-success")
        filter_layout.addWidget(self.gst_export_btn)

        self.gst_json_btn = QPushButton("Export GSTR-1 JSON")
        self.gst_json_btn.clicked.connect(self.export_gstr1_json)
        self.gst_json_btn.setProperty("class", "btn-secondary")
        filter_layout.addWidget(self.gst_json_btn)

        self.eway_json_btn = QPushButton("Export E-Way Bill JSON")
        self.eway_json_btn.clicked.connect(self.export_eway_json)
        self.eway_json_btn.setProperty("class", "btn-secondary")
        filter_layout.addWidget(self.eway_json_btn)

        filter_layout.addStretch()
        main_layout.addLayout(filter_layout)

        # 2. Summary Cards layout
        summary_grid = QGridLayout()
        summary_grid.setSpacing(15)

        # Sales/Output Tax Card
        sales_card = QFrame()
        sales_card.setFrameShape(QFrame.StyledPanel)
        sales_card.setProperty("class", "CardFrame")
        sales_card_layout = QVBoxLayout(sales_card)
        self.lbl_taxable_sales = QLabel("₹0.00")
        self.lbl_taxable_sales.setStyleSheet("font-size: 20px; font-weight: bold; color: #8fd53b;")
        self.lbl_output_tax = QLabel("₹0.00")
        self.lbl_output_tax.setStyleSheet("font-size: 16px; font-weight: bold; color: #34d399;")
        sales_card_layout.addWidget(QLabel("<b>Outward Supplies (Sales)</b>"))
        sales_card_layout.addWidget(QLabel("Taxable Value:"))
        sales_card_layout.addWidget(self.lbl_taxable_sales)
        sales_card_layout.addWidget(QLabel("Total Output GST:"))
        sales_card_layout.addWidget(self.lbl_output_tax)
        summary_grid.addWidget(sales_card, 0, 0)

        # Purchases/Input Tax Card
        purchases_card = QFrame()
        purchases_card.setFrameShape(QFrame.StyledPanel)
        purchases_card.setProperty("class", "CardFrame")
        purchases_card_layout = QVBoxLayout(purchases_card)
        self.lbl_taxable_purchases = QLabel("₹0.00")
        self.lbl_taxable_purchases.setStyleSheet("font-size: 20px; font-weight: bold; color: #3b82f6;")
        self.lbl_input_tax = QLabel("₹0.00")
        self.lbl_input_tax.setStyleSheet("font-size: 16px; font-weight: bold; color: #60a5fa;")
        purchases_card_layout.addWidget(QLabel("<b>Inward Supplies (Purchases)</b>"))
        purchases_card_layout.addWidget(QLabel("Taxable Value:"))
        purchases_card_layout.addWidget(self.lbl_taxable_purchases)
        purchases_card_layout.addWidget(QLabel("Total ITC / Input GST:"))
        purchases_card_layout.addWidget(self.lbl_input_tax)
        summary_grid.addWidget(purchases_card, 0, 1)

        # Net Tax Card
        net_card = QFrame()
        net_card.setFrameShape(QFrame.StyledPanel)
        net_card.setProperty("class", "CardFrame")
        net_card_layout = QVBoxLayout(net_card)
        self.lbl_net_payable = QLabel("₹0.00")
        self.lbl_net_payable.setStyleSheet("font-size: 24px; font-weight: bold; color: #ef4444;")
        net_card_layout.addWidget(QLabel("<b>Consolidated Net Position</b>"))
        net_card_layout.addWidget(QLabel("Net GST Payable (Output - Input):"))
        net_card_layout.addWidget(self.lbl_net_payable)
        net_card_layout.addStretch()
        summary_grid.addWidget(net_card, 0, 2)

        main_layout.addLayout(summary_grid)

        # 3. Sub-tabs for Slab-wise Summary, GSTR-1 and GSTR-2 tables
        self.gstr_subtabs = QTabWidget()
        
        # Slab-Wise Summary Tab
        slabs_tab = QWidget()
        slabs_layout = QVBoxLayout(slabs_tab)
        self.gst_slabs_table = QTableWidget()
        self.gst_slabs_table.setColumnCount(12)
        self.gst_slabs_table.setHorizontalHeaderLabels([
            "GST Slab", "Sales Taxable (₹)", "Output CGST (₹)", "Output SGST (₹)", "Output IGST (₹)", "Total Output GST (₹)",
            "Purchase Taxable (₹)", "Input CGST (₹)", "Input SGST (₹)", "Input IGST (₹)", "Total Input ITC (₹)", "Net Position (₹)"
        ])
        self.gst_slabs_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.gst_slabs_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        slabs_layout.addWidget(self.gst_slabs_table)
        self.gstr_subtabs.addTab(slabs_tab, "📊 GST Slab Breakdown (0%, 5%, 12%, 18%, 28%)")

        # GSTR-1 Tab
        gstr1_tab = QWidget()
        gstr1_layout = QVBoxLayout(gstr1_tab)
        self.gstr1_table = QTableWidget()
        self.gstr1_table.setColumnCount(10)
        self.gstr1_table.setHorizontalHeaderLabels([
            "Invoice No", "Date", "Customer Name", "GSTIN", 
            "Taxable Value (₹)", "CGST (₹)", "SGST (₹)", "IGST (₹)", "Total GST (₹)", "Invoice Total (₹)"
        ])
        self.gstr1_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        gstr1_layout.addWidget(self.gstr1_table)
        self.gstr_subtabs.addTab(gstr1_tab, "📄 GSTR-1 (Sales Output Tax)")

        # GSTR-2 Tab
        gstr2_tab = QWidget()
        gstr2_layout = QVBoxLayout(gstr2_tab)
        self.gstr2_table = QTableWidget()
        self.gstr2_table.setColumnCount(10)
        self.gstr2_table.setHorizontalHeaderLabels([
            "Invoice No", "Date", "Supplier Name", "GSTIN", 
            "Taxable Value (₹)", "CGST (₹)", "SGST (₹)", "IGST (₹)", "Total GST (₹)", "Invoice Total (₹)"
        ])
        self.gstr2_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        gstr2_layout.addWidget(self.gstr2_table)
        self.gstr_subtabs.addTab(gstr2_tab, "📑 GSTR-2 (Purchases ITC)")

        # GSTR-3B Summary Tab
        gstr3b_tab = QWidget()
        gstr3b_l = QVBoxLayout(gstr3b_tab)
        self.gstr3b_table = QTableWidget(0, 6)
        self.gstr3b_table.setHorizontalHeaderLabels(["GSTR-3B Section", "Taxable Value (₹)", "IGST (₹)", "CGST (₹)", "SGST (₹)", "Total Tax (₹)"])
        self.gstr3b_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        gstr3b_l.addWidget(self.gstr3b_table)
        self.gstr_subtabs.addTab(gstr3b_tab, "📋 GSTR-3B Summary")

        # B2B / B2CS Tab
        b2b_tab = QWidget()
        b2b_l = QVBoxLayout(b2b_tab)
        b2b_l.addWidget(QLabel("<b>B2B Registered Invoices (GSTIN Holders):</b>"))
        self.b2b_table = QTableWidget(0, 8)
        self.b2b_table.setHorizontalHeaderLabels(["Invoice No", "Date", "Customer", "GSTIN", "POS", "Taxable (₹)", "Total GST (₹)", "Total (₹)"])
        self.b2b_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        b2b_l.addWidget(self.b2b_table, 1)
        b2b_l.addWidget(QLabel("<b>B2CS Consolidated Supplies (Unregistered):</b>"))
        self.b2cs_table = QTableWidget(0, 8)
        self.b2cs_table.setHorizontalHeaderLabels(["POS", "Supply Type", "Rate %", "Taxable (₹)", "CGST (₹)", "SGST (₹)", "IGST (₹)", "Total GST (₹)"])
        self.b2cs_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        b2b_l.addWidget(self.b2cs_table, 1)
        self.gstr_subtabs.addTab(b2b_tab, "🏢 B2B && B2CS")

        # CDNR & HSN Tab
        hsn_tab = QWidget()
        hsn_l = QVBoxLayout(hsn_tab)
        hsn_l.addWidget(QLabel("<b>HSN / SAC Outward Summary:</b>"))
        self.hsn_table = QTableWidget(0, 8)
        self.hsn_table.setHorizontalHeaderLabels(["HSN/SAC", "UQC", "Total Qty", "Taxable (₹)", "IGST (₹)", "CGST (₹)", "SGST (₹)", "Total Value (₹)"])
        self.hsn_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.hsn_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        hsn_l.addWidget(self.hsn_table, 1)
        hsn_l.addWidget(QLabel("<b>Credit / Debit Notes (CDNR):</b>"))
        self.cdnr_table = QTableWidget(0, 7)
        self.cdnr_table.setHorizontalHeaderLabels(["Note Type", "Note No", "Date", "Party", "GSTIN", "Taxable (₹)", "Total Note (₹)"])
        self.cdnr_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        hsn_l.addWidget(self.cdnr_table, 1)
        self.gstr_subtabs.addTab(hsn_tab, "🏷️ HSN && CDNR")

        main_layout.addWidget(self.gstr_subtabs)

    def fetch_gst_data(self):
        from_dt = self.gst_from_date.date().toPython()
        to_dt = self.gst_to_date.date().toPython()

        session = Session()
        try:
            # Query Sales (GSTR-1) with items
            sales = session.query(SalesMaster).options(
                joinedload(SalesMaster.customer),
                joinedload(SalesMaster.items)
            ).filter(
                SalesMaster.date >= from_dt,
                SalesMaster.date <= to_dt,
                SalesMaster.gst_enabled == True
            ).order_by(SalesMaster.date.desc()).all()

            # Query Purchases (GSTR-2) with items
            purchases = session.query(PurchaseMaster).options(
                joinedload(PurchaseMaster.supplier),
                joinedload(PurchaseMaster.items)
            ).filter(
                PurchaseMaster.date >= from_dt,
                PurchaseMaster.date <= to_dt,
                PurchaseMaster.gst_enabled == True
            ).order_by(PurchaseMaster.date.desc()).all()

            # Initialize GST Slab structures for 0%, 5%, 12%, 18%, 28%
            slabs = [0.0, 5.0, 12.0, 18.0, 28.0]
            slab_labels = {
                0.0: "0% (Exempt/Nil)",
                5.0: "5% Slab",
                12.0: "12% Slab",
                18.0: "18% Slab",
                28.0: "28% Slab"
            }
            sales_slab_data = {r: {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total_gst": 0.0} for r in slabs}
            purch_slab_data = {r: {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total_gst": 0.0} for r in slabs}

            # Process Sales
            total_taxable_sales = 0.0
            total_output_tax = 0.0
            self.gstr1_table.setRowCount(len(sales))
            for i, s in enumerate(sales):
                cust_name = s.customer.name if s.customer else "Walk-in Customer"
                cust_gstin = getattr(s.customer, 'gst', '') or 'N/A'
                taxable = getattr(s, 'taxable_amount', s.total_amount) or s.total_amount
                cgst = getattr(s, 'total_cgst', 0.0) or 0.0
                sgst = getattr(s, 'total_sgst', 0.0) or 0.0
                igst = getattr(s, 'total_igst', 0.0) or 0.0
                gst = getattr(s, 'total_gst', 0.0) or 0.0
                total_bill = s.total_amount

                total_taxable_sales += taxable
                total_output_tax += gst

                # Aggregate by item GST slab
                gst_type = getattr(s, 'gst_type', 'CGST+SGST')
                if s.items:
                    for item in s.items:
                        r_raw = float(getattr(item, 'gst_rate', 0.0) or 0.0)
                        # Match to closest standard slab
                        r_match = min(slabs, key=lambda x: abs(x - r_raw))
                        stored_taxable = getattr(item, 'taxable_value', None)
                        if stored_taxable is not None and stored_taxable > 0:
                            i_taxable = float(stored_taxable)
                            i_tax = float(getattr(item, 'tax_amount', 0.0) or 0.0)
                            i_cgst = float(getattr(item, 'cgst_amount', 0.0) or 0.0)
                            i_sgst = float(getattr(item, 'sgst_amount', 0.0) or 0.0)
                            i_igst = float(getattr(item, 'igst_amount', 0.0) or 0.0)
                        else:
                            calc = calculate_gst_line(
                                item.rate, item.qty, r_raw, gst_type, gst_enabled=True,
                                discount=getattr(item, 'discount', 0.0) or 0.0,
                                tax_mode=effective_sale_tax_mode(s)
                            )
                            i_taxable = calc["taxable_value"]
                            i_tax = calc["tax_amount"]
                            i_cgst = calc["cgst_amount"]
                            i_sgst = calc["sgst_amount"]
                            i_igst = calc["igst_amount"]

                        sales_slab_data[r_match]["taxable"] += i_taxable
                        sales_slab_data[r_match]["cgst"] += i_cgst
                        sales_slab_data[r_match]["sgst"] += i_sgst
                        sales_slab_data[r_match]["igst"] += i_igst
                        sales_slab_data[r_match]["total_gst"] += i_tax
                else:
                    # Fallback to default 18% slab if no item records
                    sales_slab_data[18.0]["taxable"] += taxable
                    sales_slab_data[18.0]["cgst"] += cgst
                    sales_slab_data[18.0]["sgst"] += sgst
                    sales_slab_data[18.0]["igst"] += igst
                    sales_slab_data[18.0]["total_gst"] += gst

                self.gstr1_table.setItem(i, 0, QTableWidgetItem(s.invoice_number))
                self.gstr1_table.setItem(i, 1, QTableWidgetItem(s.date.strftime("%Y-%m-%d")))
                self.gstr1_table.setItem(i, 2, QTableWidgetItem(cust_name))
                self.gstr1_table.setItem(i, 3, QTableWidgetItem(cust_gstin))
                self.gstr1_table.setItem(i, 4, QTableWidgetItem(f"{taxable:.2f}"))
                self.gstr1_table.setItem(i, 5, QTableWidgetItem(f"{cgst:.2f}"))
                self.gstr1_table.setItem(i, 6, QTableWidgetItem(f"{sgst:.2f}"))
                self.gstr1_table.setItem(i, 7, QTableWidgetItem(f"{igst:.2f}"))
                self.gstr1_table.setItem(i, 8, QTableWidgetItem(f"{gst:.2f}"))
                self.gstr1_table.setItem(i, 9, QTableWidgetItem(f"{total_bill:.2f}"))

            # Process Purchases
            total_taxable_purchases = 0.0
            total_input_tax = 0.0
            self.gstr2_table.setRowCount(len(purchases))
            for i, p in enumerate(purchases):
                supp_name = p.supplier.name if p.supplier else "Unknown Supplier"
                supp_gstin = getattr(p.supplier, 'gst', '') or 'N/A'
                taxable = getattr(p, 'taxable_amount', p.total_amount) or p.total_amount
                cgst = getattr(p, 'total_cgst', 0.0) or 0.0
                sgst = getattr(p, 'total_sgst', 0.0) or 0.0
                igst = getattr(p, 'total_igst', 0.0) or 0.0
                gst = getattr(p, 'total_gst', 0.0) or 0.0
                total_bill = p.total_amount

                total_taxable_purchases += taxable
                total_input_tax += gst

                # Aggregate by purchase item GST slab
                gst_type = getattr(p, 'gst_type', 'CGST+SGST')
                if p.items:
                    for item in p.items:
                        r_raw = float(getattr(item, 'gst_rate', 0.0) or 0.0)
                        r_match = min(slabs, key=lambda x: abs(x - r_raw))
                        i_taxable = getattr(item, 'taxable_value', 0.0) or (item.qty * item.rate)
                        if i_taxable < 0:
                            i_taxable = 0.0
                        i_tax = getattr(item, 'tax_amount', 0.0) or (i_taxable * (r_match / 100.0))
                        i_cgst = getattr(item, 'cgst_amount', 0.0) or (i_tax / 2.0 if gst_type == 'CGST+SGST' else 0.0)
                        i_sgst = getattr(item, 'sgst_amount', 0.0) or (i_tax / 2.0 if gst_type == 'CGST+SGST' else 0.0)
                        i_igst = getattr(item, 'igst_amount', 0.0) or (i_tax if gst_type != 'CGST+SGST' else 0.0)

                        purch_slab_data[r_match]["taxable"] += i_taxable
                        purch_slab_data[r_match]["cgst"] += i_cgst
                        purch_slab_data[r_match]["sgst"] += i_sgst
                        purch_slab_data[r_match]["igst"] += i_igst
                        purch_slab_data[r_match]["total_gst"] += i_tax
                else:
                    purch_slab_data[18.0]["taxable"] += taxable
                    purch_slab_data[18.0]["cgst"] += cgst
                    purch_slab_data[18.0]["sgst"] += sgst
                    purch_slab_data[18.0]["igst"] += igst
                    purch_slab_data[18.0]["total_gst"] += gst

                self.gstr2_table.setItem(i, 0, QTableWidgetItem(p.invoice_number))
                self.gstr2_table.setItem(i, 1, QTableWidgetItem(p.date.strftime("%Y-%m-%d")))
                self.gstr2_table.setItem(i, 2, QTableWidgetItem(supp_name))
                self.gstr2_table.setItem(i, 3, QTableWidgetItem(supp_gstin))
                self.gstr2_table.setItem(i, 4, QTableWidgetItem(f"{taxable:.2f}"))
                self.gstr2_table.setItem(i, 5, QTableWidgetItem(f"{cgst:.2f}"))
                self.gstr2_table.setItem(i, 6, QTableWidgetItem(f"{sgst:.2f}"))
                self.gstr2_table.setItem(i, 7, QTableWidgetItem(f"{igst:.2f}"))
                self.gstr2_table.setItem(i, 8, QTableWidgetItem(f"{gst:.2f}"))
                self.gstr2_table.setItem(i, 9, QTableWidgetItem(f"{total_bill:.2f}"))

            # Reconcile GST slabs & totals net of Credit Notes (Sales Returns) & Debit Notes (Purchase Returns)
            from ui.reports.accounting_tabs import build_gst_compliance_data
            comp = build_gst_compliance_data(session, from_dt, to_dt)
            sales_slab_data = comp["sales_slab"]
            purch_slab_data = comp["purch_slab"]
            total_taxable_sales = comp["net_s_taxable"]
            total_output_tax = comp["net_s_gst"]
            total_taxable_purchases = comp["net_p_taxable"]
            total_input_tax = comp["net_p_gst"]

            # Populate GST Slab Breakdown Table (5 slab rows + 1 total row)
            self.gst_slabs_table.setRowCount(len(slabs) + 1)
            tot_s_taxable = 0.0
            tot_s_cgst = 0.0
            tot_s_sgst = 0.0
            tot_s_igst = 0.0
            tot_s_gst = 0.0
            tot_p_taxable = 0.0
            tot_p_cgst = 0.0
            tot_p_sgst = 0.0
            tot_p_igst = 0.0
            tot_p_gst = 0.0
            tot_net = 0.0

            for row_idx, r in enumerate(slabs):
                s_d = sales_slab_data[r]
                p_d = purch_slab_data[r]
                net_pos = s_d["total_gst"] - p_d["total_gst"]

                tot_s_taxable += s_d["taxable"]
                tot_s_cgst += s_d["cgst"]
                tot_s_sgst += s_d["sgst"]
                tot_s_igst += s_d["igst"]
                tot_s_gst += s_d["total_gst"]

                tot_p_taxable += p_d["taxable"]
                tot_p_cgst += p_d["cgst"]
                tot_p_sgst += p_d["sgst"]
                tot_p_igst += p_d["igst"]
                tot_p_gst += p_d["total_gst"]
                tot_net += net_pos

                self.gst_slabs_table.setItem(row_idx, 0, QTableWidgetItem(slab_labels[r]))
                self.gst_slabs_table.setItem(row_idx, 1, QTableWidgetItem(f"{format_inr(s_d['taxable'])}"))
                self.gst_slabs_table.setItem(row_idx, 2, QTableWidgetItem(f"{format_inr(s_d['cgst'])}"))
                self.gst_slabs_table.setItem(row_idx, 3, QTableWidgetItem(f"{format_inr(s_d['sgst'])}"))
                self.gst_slabs_table.setItem(row_idx, 4, QTableWidgetItem(f"{format_inr(s_d['igst'])}"))
                self.gst_slabs_table.setItem(row_idx, 5, QTableWidgetItem(f"{format_inr(s_d['total_gst'])}"))
                self.gst_slabs_table.setItem(row_idx, 6, QTableWidgetItem(f"{format_inr(p_d['taxable'])}"))
                self.gst_slabs_table.setItem(row_idx, 7, QTableWidgetItem(f"{format_inr(p_d['cgst'])}"))
                self.gst_slabs_table.setItem(row_idx, 8, QTableWidgetItem(f"{format_inr(p_d['sgst'])}"))
                self.gst_slabs_table.setItem(row_idx, 9, QTableWidgetItem(f"{format_inr(p_d['igst'])}"))
                self.gst_slabs_table.setItem(row_idx, 10, QTableWidgetItem(f"{format_inr(p_d['total_gst'])}"))
                
                net_txt = f"₹{format_inr(net_pos)} (Payable)" if net_pos >= 0 else f"₹{format_inr(abs(net_pos))} (ITC)"
                net_item = QTableWidgetItem(net_txt)
                self.gst_slabs_table.setItem(row_idx, 11, net_item)

            # Summary Total Row
            tot_row = len(slabs)
            self.gst_slabs_table.setItem(tot_row, 0, QTableWidgetItem("TOTAL ALL SLABS"))
            self.gst_slabs_table.setItem(tot_row, 1, QTableWidgetItem(f"{format_inr(tot_s_taxable)}"))
            self.gst_slabs_table.setItem(tot_row, 2, QTableWidgetItem(f"{format_inr(tot_s_cgst)}"))
            self.gst_slabs_table.setItem(tot_row, 3, QTableWidgetItem(f"{format_inr(tot_s_sgst)}"))
            self.gst_slabs_table.setItem(tot_row, 4, QTableWidgetItem(f"{format_inr(tot_s_igst)}"))
            self.gst_slabs_table.setItem(tot_row, 5, QTableWidgetItem(f"{format_inr(tot_s_gst)}"))
            self.gst_slabs_table.setItem(tot_row, 6, QTableWidgetItem(f"{format_inr(tot_p_taxable)}"))
            self.gst_slabs_table.setItem(tot_row, 7, QTableWidgetItem(f"{format_inr(tot_p_cgst)}"))
            self.gst_slabs_table.setItem(tot_row, 8, QTableWidgetItem(f"{format_inr(tot_p_sgst)}"))
            self.gst_slabs_table.setItem(tot_row, 9, QTableWidgetItem(f"{format_inr(tot_p_igst)}"))
            self.gst_slabs_table.setItem(tot_row, 10, QTableWidgetItem(f"{format_inr(tot_p_gst)}"))
            
            net_tot_txt = f"₹{format_inr(tot_net)} (Payable)" if tot_net >= 0 else f"₹{format_inr(abs(tot_net))} (ITC)"
            self.gst_slabs_table.setItem(tot_row, 11, QTableWidgetItem(net_tot_txt))

            # Populate B2B, B2CS, GSTR-3B, HSN, CDNR sub-tabs from consolidated compliance engine
            if hasattr(self, "gstr3b_table"):
                r3b = comp.get("gstr3b_rows", [])
                self.gstr3b_table.setRowCount(len(r3b))
                for idx_r, row_d in enumerate(r3b):
                    self.gstr3b_table.setItem(idx_r, 0, QTableWidgetItem(row_d["Section"]))
                    self.gstr3b_table.setItem(idx_r, 1, QTableWidgetItem(format_inr(row_d["Taxable Value"])))
                    self.gstr3b_table.setItem(idx_r, 2, QTableWidgetItem(format_inr(row_d["IGST"])))
                    self.gstr3b_table.setItem(idx_r, 3, QTableWidgetItem(format_inr(row_d["CGST"])))
                    self.gstr3b_table.setItem(idx_r, 4, QTableWidgetItem(format_inr(row_d["SGST"])))
                    self.gstr3b_table.setItem(idx_r, 5, QTableWidgetItem(format_inr(row_d["Total Tax"])))

            if hasattr(self, "b2b_table"):
                b2b_r = comp.get("b2b_rows", [])
                self.b2b_table.setRowCount(len(b2b_r))
                for idx_r, row_d in enumerate(b2b_r):
                    self.b2b_table.setItem(idx_r, 0, QTableWidgetItem(row_d["Invoice No"]))
                    self.b2b_table.setItem(idx_r, 1, QTableWidgetItem(row_d["Date"]))
                    self.b2b_table.setItem(idx_r, 2, QTableWidgetItem(row_d["Customer"]))
                    self.b2b_table.setItem(idx_r, 3, QTableWidgetItem(row_d["GSTIN"]))
                    self.b2b_table.setItem(idx_r, 4, QTableWidgetItem(row_d["POS"]))
                    self.b2b_table.setItem(idx_r, 5, QTableWidgetItem(format_inr(row_d["Taxable Value"])))
                    self.b2b_table.setItem(idx_r, 6, QTableWidgetItem(format_inr(row_d["Total GST"])))
                    self.b2b_table.setItem(idx_r, 7, QTableWidgetItem(format_inr(row_d["Invoice Total"])))

            if hasattr(self, "b2cs_table"):
                b2cs_r = comp.get("b2cs_rows", [])
                self.b2cs_table.setRowCount(len(b2cs_r))
                for idx_r, row_d in enumerate(b2cs_r):
                    self.b2cs_table.setItem(idx_r, 0, QTableWidgetItem(row_d["POS"]))
                    self.b2cs_table.setItem(idx_r, 1, QTableWidgetItem(row_d["Supply Type"]))
                    self.b2cs_table.setItem(idx_r, 2, QTableWidgetItem(f"{row_d.get('GST Rate', 0):.0f}%"))
                    self.b2cs_table.setItem(idx_r, 3, QTableWidgetItem(format_inr(row_d["Taxable Value"])))
                    self.b2cs_table.setItem(idx_r, 4, QTableWidgetItem(format_inr(row_d["CGST"])))
                    self.b2cs_table.setItem(idx_r, 5, QTableWidgetItem(format_inr(row_d["SGST"])))
                    self.b2cs_table.setItem(idx_r, 6, QTableWidgetItem(format_inr(row_d["IGST"])))
                    self.b2cs_table.setItem(idx_r, 7, QTableWidgetItem(format_inr(row_d["Total GST"])))

            if hasattr(self, "hsn_table"):
                hsn_r = comp.get("hsn_rows", [])
                self.hsn_table.setRowCount(len(hsn_r))
                for idx_r, row_d in enumerate(hsn_r):
                    self.hsn_table.setItem(idx_r, 0, QTableWidgetItem(row_d["HSN"]))
                    self.hsn_table.setItem(idx_r, 1, QTableWidgetItem(row_d["UQC"]))
                    self.hsn_table.setItem(idx_r, 2, QTableWidgetItem(f"{row_d['Total Qty']:.2f}"))
                    self.hsn_table.setItem(idx_r, 3, QTableWidgetItem(format_inr(row_d["Taxable Value"])))
                    self.hsn_table.setItem(idx_r, 4, QTableWidgetItem(format_inr(row_d["IGST"])))
                    self.hsn_table.setItem(idx_r, 5, QTableWidgetItem(format_inr(row_d["CGST"])))
                    self.hsn_table.setItem(idx_r, 6, QTableWidgetItem(format_inr(row_d["SGST"])))
                    self.hsn_table.setItem(idx_r, 7, QTableWidgetItem(format_inr(row_d["Total Value"])))

            if hasattr(self, "cdnr_table"):
                cdnr_r = comp.get("cdnr_rows", [])
                self.cdnr_table.setRowCount(len(cdnr_r))
                for idx_r, row_d in enumerate(cdnr_r):
                    self.cdnr_table.setItem(idx_r, 0, QTableWidgetItem(row_d["Note Type"]))
                    self.cdnr_table.setItem(idx_r, 1, QTableWidgetItem(row_d["Note No"]))
                    self.cdnr_table.setItem(idx_r, 2, QTableWidgetItem(row_d["Date"]))
                    self.cdnr_table.setItem(idx_r, 3, QTableWidgetItem(row_d["Party"]))
                    self.cdnr_table.setItem(idx_r, 4, QTableWidgetItem(row_d["GSTIN"]))
                    self.cdnr_table.setItem(idx_r, 5, QTableWidgetItem(format_inr(row_d["Taxable Value"])))
                    self.cdnr_table.setItem(idx_r, 6, QTableWidgetItem(format_inr(row_d["Note Total"])))

            # Update summary header cards
            self.lbl_taxable_sales.setText(f"₹{format_inr(total_taxable_sales)}")
            self.lbl_output_tax.setText(f"₹{format_inr(total_output_tax)}")

            self.lbl_taxable_purchases.setText(f"₹{format_inr(total_taxable_purchases)}")
            self.lbl_input_tax.setText(f"₹{format_inr(total_input_tax)}")

            net_payable = total_output_tax - total_input_tax
            if net_payable >= 0:
                self.lbl_net_payable.setText(f"₹{format_inr(net_payable)} (Payable)")
                self.lbl_net_payable.setStyleSheet("font-size: 24px; font-weight: bold; color: #ef4444;")
            else:
                self.lbl_net_payable.setText(f"₹{format_inr(abs(net_payable))} (ITC Refund)")
                self.lbl_net_payable.setStyleSheet("font-size: 24px; font-weight: bold; color: #8fd53b;")

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to fetch GST data: {e}")
        finally:
            session.close()

    def export_gst_excel(self):
        # Ask where to save
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Save GST Return Excel", "GST_Return_Report.xlsx", "Excel Files (*.xlsx)"
        )
        if not file_path:
            return

        session = Session()
        try:
            import pandas as pd
            from_dt = self.gst_from_date.date().toPython()
            to_dt = self.gst_to_date.date().toPython()

            # Query GSTR-1 and GSTR-2 datasets with items
            sales = session.query(SalesMaster).options(
                joinedload(SalesMaster.customer),
                joinedload(SalesMaster.items)
            ).filter(
                SalesMaster.date >= from_dt,
                SalesMaster.date <= to_dt,
                SalesMaster.gst_enabled == True
            ).all()

            purchases = session.query(PurchaseMaster).options(
                joinedload(PurchaseMaster.supplier),
                joinedload(PurchaseMaster.items)
            ).filter(
                PurchaseMaster.date >= from_dt,
                PurchaseMaster.date <= to_dt,
                PurchaseMaster.gst_enabled == True
            ).all()

            # Map GSTR-1
            gstr1_list = []
            for s in sales:
                gstr1_list.append({
                    "Invoice Number": s.invoice_number,
                    "Invoice Date": s.date.strftime("%Y-%m-%d"),
                    "Customer Name": s.customer.name if s.customer else "Walk-in Customer",
                    "Customer GSTIN": getattr(s.customer, 'gst', '') or '',
                    "Taxable Value": getattr(s, 'taxable_amount', s.total_amount) or s.total_amount,
                    "CGST": getattr(s, 'total_cgst', 0.0) or 0.0,
                    "SGST": getattr(s, 'total_sgst', 0.0) or 0.0,
                    "IGST": getattr(s, 'total_igst', 0.0) or 0.0,
                    "Total GST": getattr(s, 'total_gst', 0.0) or 0.0,
                    "Invoice Total": s.total_amount
                })
            df_gstr1 = pd.DataFrame(gstr1_list)

            # Map GSTR-2
            gstr2_list = []
            for p in purchases:
                gstr2_list.append({
                    "Invoice Number": p.invoice_number,
                    "Invoice Date": p.date.strftime("%Y-%m-%d"),
                    "Supplier Name": p.supplier.name if p.supplier else "Unknown Supplier",
                    "Supplier GSTIN": getattr(p.supplier, 'gst', '') or '',
                    "Taxable Value": getattr(p, 'taxable_amount', p.total_amount) or p.total_amount,
                    "CGST": getattr(p, 'total_cgst', 0.0) or 0.0,
                    "SGST": getattr(p, 'total_sgst', 0.0) or 0.0,
                    "IGST": getattr(p, 'total_igst', 0.0) or 0.0,
                    "Total GST": getattr(p, 'total_gst', 0.0) or 0.0,
                    "Invoice Total": p.total_amount
                })
            df_gstr2 = pd.DataFrame(gstr2_list)

            # Compute Slab-wise breakdown for 0%, 5%, 12%, 18%, 28%
            slabs = [0.0, 5.0, 12.0, 18.0, 28.0]
            slab_labels = {0.0: "0% (Exempt/Nil)", 5.0: "5%", 12.0: "12%", 18.0: "18%", 28.0: "28%"}
            sales_slab = {r: {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total_gst": 0.0} for r in slabs}
            purch_slab = {r: {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total_gst": 0.0} for r in slabs}

            for s in sales:
                gst_type = getattr(s, 'gst_type', 'CGST+SGST')
                for item in s.items:
                    r_raw = float(getattr(item, 'gst_rate', 0.0) or 0.0)
                    r_match = min(slabs, key=lambda x: abs(x - r_raw))
                    stored_taxable = getattr(item, 'taxable_value', None)
                    if stored_taxable is not None and stored_taxable > 0:
                        i_taxable = float(stored_taxable)
                        i_tax = float(getattr(item, 'tax_amount', 0.0) or 0.0)
                        i_cgst = float(getattr(item, 'cgst_amount', 0.0) or 0.0)
                        i_sgst = float(getattr(item, 'sgst_amount', 0.0) or 0.0)
                        i_igst = float(getattr(item, 'igst_amount', 0.0) or 0.0)
                    else:
                        calc = calculate_gst_line(
                            item.rate, item.qty, r_raw, gst_type, gst_enabled=True,
                            discount=getattr(item, 'discount', 0.0) or 0.0,
                            tax_mode=effective_sale_tax_mode(s)
                        )
                        i_taxable = calc["taxable_value"]
                        i_tax = calc["tax_amount"]
                        i_cgst = calc["cgst_amount"]
                        i_sgst = calc["sgst_amount"]
                        i_igst = calc["igst_amount"]

                    sales_slab[r_match]["taxable"] += i_taxable
                    sales_slab[r_match]["cgst"] += i_cgst
                    sales_slab[r_match]["sgst"] += i_sgst
                    sales_slab[r_match]["igst"] += i_igst
                    sales_slab[r_match]["total_gst"] += i_tax

            for p in purchases:
                gst_type = getattr(p, 'gst_type', 'CGST+SGST')
                for item in p.items:
                    r_raw = float(getattr(item, 'gst_rate', 0.0) or 0.0)
                    r_match = min(slabs, key=lambda x: abs(x - r_raw))
                    i_taxable = getattr(item, 'taxable_value', 0.0) or (item.qty * item.rate)
                    if i_taxable < 0:
                        i_taxable = 0.0
                    i_tax = getattr(item, 'tax_amount', 0.0) or (i_taxable * (r_match / 100.0))
                    i_cgst = getattr(item, 'cgst_amount', 0.0) or (i_tax / 2.0 if gst_type == 'CGST+SGST' else 0.0)
                    i_sgst = getattr(item, 'sgst_amount', 0.0) or (i_tax / 2.0 if gst_type == 'CGST+SGST' else 0.0)
                    i_igst = getattr(item, 'igst_amount', 0.0) or (i_tax if gst_type != 'CGST+SGST' else 0.0)

                    purch_slab[r_match]["taxable"] += i_taxable
                    purch_slab[r_match]["cgst"] += i_cgst
                    purch_slab[r_match]["sgst"] += i_sgst
                    purch_slab[r_match]["igst"] += i_igst
                    purch_slab[r_match]["total_gst"] += i_tax

            from ui.reports.accounting_tabs import build_gst_compliance_data
            comp = build_gst_compliance_data(session, from_dt, to_dt)
            sales_slab = comp["sales_slab"]
            purch_slab = comp["purch_slab"]

            slab_list = []
            for r in slabs:
                s_d = sales_slab[r]
                p_d = purch_slab[r]
                net_p = s_d["total_gst"] - p_d["total_gst"]
                slab_list.append({
                    "GST Slab": slab_labels[r],
                    "Sales Taxable (₹)": s_d["taxable"],
                    "Output CGST (₹)": s_d["cgst"],
                    "Output SGST (₹)": s_d["sgst"],
                    "Output IGST (₹)": s_d["igst"],
                    "Total Output Tax (₹)": s_d["total_gst"],
                    "Purchase Taxable (₹)": p_d["taxable"],
                    "Input CGST (₹)": p_d["cgst"],
                    "Input SGST (₹)": p_d["sgst"],
                    "Input IGST (₹)": p_d["igst"],
                    "Total Input ITC (₹)": p_d["total_gst"],
                    "Net GST Position (₹)": net_p
                })
            df_slabs = pd.DataFrame(slab_list)

            # Consolidated Summary (Net of Credit & Debit Notes)
            total_taxable_s = comp["net_s_taxable"]
            total_gst_s = comp["net_s_gst"]
            total_taxable_p = comp["net_p_taxable"]
            total_gst_p = comp["net_p_gst"]
            net_payable = total_gst_s - total_gst_p

            summary_data = [
                {"Metric": "Outward Supplies (Sales Net of Credit Notes) - Taxable Value", "Amount (₹)": total_taxable_s},
                {"Metric": "Outward Supplies (Sales Net of Credit Notes) - Output GST Liability", "Amount (₹)": total_gst_s},
                {"Metric": "Inward Supplies (Purchases Net of Debit Notes) - Taxable Value", "Amount (₹)": total_taxable_p},
                {"Metric": "Inward Supplies (Purchases Net of Debit Notes) - Input GST Credit (ITC)", "Amount (₹)": total_gst_p},
                {"Metric": "Net Position (Output Tax - ITC)", "Amount (₹)": net_payable}
            ]
            df_summary = pd.DataFrame(summary_data)

            # Write to Excel Sheets
            with pd.ExcelWriter(file_path, engine='xlsxwriter') as writer:
                df_summary.to_excel(writer, sheet_name="Consolidated Summary", index=False)
                pd.DataFrame(comp["gstr3b_rows"]).to_excel(writer, sheet_name="GSTR-3B Summary", index=False)
                df_slabs.to_excel(writer, sheet_name="GST Slabs (0-28%)", index=False)
                df_gstr1.to_excel(writer, sheet_name="GSTR-1 (Sales)", index=False)
                df_gstr2.to_excel(writer, sheet_name="GSTR-2 (Purchases)", index=False)
                pd.DataFrame(comp["b2b_rows"]).to_excel(writer, sheet_name="GSTR-1 B2B", index=False)
                pd.DataFrame(comp["b2cl_rows"]).to_excel(writer, sheet_name="GSTR-1 B2CL", index=False)
                pd.DataFrame(comp["b2cs_rows"]).to_excel(writer, sheet_name="GSTR-1 B2CS", index=False)
                pd.DataFrame(comp["cdnr_rows"]).to_excel(writer, sheet_name="Credit & Debit Notes", index=False)
                pd.DataFrame(comp["hsn_rows"]).to_excel(writer, sheet_name="HSN Summary", index=False)

            QMessageBox.information(self, "Success", f"GST Excel Return successfully written to:\n{file_path}")

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to export GST Excel: {e}")
        finally:
            session.close()

    def export_gstr1_json(self):
        import json
        file_path, _ = QFileDialog.getSaveFileName(self, "Save GSTR-1 JSON", "GSTR1_Return.json", "JSON Files (*.json)")
        if not file_path:
            return
        session = Session()
        try:
            from ui.reports.accounting_tabs import build_gst_compliance_data
            from_dt = self.gst_from_date.date().toPython()
            to_dt = self.gst_to_date.date().toPython()
            comp = build_gst_compliance_data(session, from_dt, to_dt)
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(comp["gstr1_json"], f, indent=2)
            QMessageBox.information(self, "Success", f"GSTR-1 JSON exported to:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to export GSTR-1 JSON: {e}")
        finally:
            session.close()

    def export_eway_json(self):
        import json
        file_path, _ = QFileDialog.getSaveFileName(self, "Save E-Way Bill JSON", "EWayBill_Export.json", "JSON Files (*.json)")
        if not file_path:
            return
        session = Session()
        try:
            from ui.reports.accounting_tabs import build_gst_compliance_data
            from_dt = self.gst_from_date.date().toPython()
            to_dt = self.gst_to_date.date().toPython()
            comp = build_gst_compliance_data(session, from_dt, to_dt)
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(comp["eway_json"], f, indent=2)
            QMessageBox.information(self, "Success", f"E-Way Bill JSON exported to:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to export E-Way Bill JSON: {e}")
        finally:
            session.close()

    def setup_stock_ledger_tab(self):
        layout = QVBoxLayout(self.stock_ledger_tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(QLabel("Product:"))
        self.sl_prod_combo = QComboBox()
        self.sl_prod_combo.setMinimumWidth(240)
        self.sl_prod_combo.currentIndexChanged.connect(self.refresh_stock_ledger)
        bar.addWidget(self.sl_prod_combo)

        bar.addWidget(QLabel("From:"))
        self.sl_from_dt = QDateEdit(QDate.currentDate().addMonths(-3))
        self.sl_from_dt.setCalendarPopup(True)
        self.sl_from_dt.setDisplayFormat("yyyy-MM-dd")
        bar.addWidget(self.sl_from_dt)

        bar.addWidget(QLabel("To:"))
        self.sl_to_dt = QDateEdit(QDate.currentDate())
        self.sl_to_dt.setCalendarPopup(True)
        self.sl_to_dt.setDisplayFormat("yyyy-MM-dd")
        bar.addWidget(self.sl_to_dt)

        btn_go = QPushButton("Load Ledger")
        btn_go.setProperty("class", "btn-primary")
        btn_go.clicked.connect(self.refresh_stock_ledger)
        bar.addWidget(btn_go)
        bar.addStretch()

        self.sl_summary_lbl = QLabel("Movements: 0 | Current Stock Value: ₹0.00")
        self.sl_summary_lbl.setStyleSheet("font-weight: 700; color: #0f766e;")
        bar.addWidget(self.sl_summary_lbl)
        layout.addLayout(bar)

        self.stock_ledger_table = QTableWidget(0, 8)
        self.stock_ledger_table.setHorizontalHeaderLabels([
            "Date", "Type", "Ref #", "Product", "In (+)", "Out (-)", "Rate (₹)", "Running Qty"
        ])
        self.stock_ledger_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.stock_ledger_table.verticalHeader().setVisible(False)
        self.stock_ledger_table.setAlternatingRowColors(True)
        self.stock_ledger_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.stock_ledger_table, 1)

    def refresh_stock_ledger(self):
        if not hasattr(self, "stock_ledger_table"):
            return
        session = Session()
        try:
            prev_pid = self.sl_prod_combo.currentData()
            self.sl_prod_combo.blockSignals(True)
            self.sl_prod_combo.clear()
            self.sl_prod_combo.addItem("-- All Products --", None)
            products = session.query(Product).order_by(Product.name).all()
            prod_map = {}
            for p in products:
                prod_map[p.id] = p
                self.sl_prod_combo.addItem(f"{p.name} ({p.product_code or p.id})", p.id)
            if prev_pid is not None:
                idx = self.sl_prod_combo.findData(prev_pid)
                if idx >= 0:
                    self.sl_prod_combo.setCurrentIndex(idx)
            self.sl_prod_combo.blockSignals(False)

            sel_pid = self.sl_prod_combo.currentData()
            f_dt = self.sl_from_dt.date().toPython()
            t_dt = self.sl_to_dt.date().toPython()

            movements = []

            def _add_mv(dt, mtype, ref, pid, qty_in, qty_out, rate):
                if not pid or (sel_pid is not None and pid != sel_pid):
                    return
                if dt is None:
                    return
                d_val = dt.date() if isinstance(dt, datetime.datetime) else dt
                movements.append({
                    "date": d_val, "type": mtype, "ref": ref or "-",
                    "pid": pid, "in": float(qty_in or 0.0),
                    "out": float(qty_out or 0.0), "rate": float(rate or 0.0),
                })

            for m in session.query(ExistingStockMaster).options(joinedload(ExistingStockMaster.items)).all():
                for it in (m.items or []):
                    q = it.base_qty if it.base_qty is not None else it.qty
                    _add_mv(m.date, "Opening/Existing Stock", m.entry_number, it.product_id, q, 0.0, it.rate)

            for m in session.query(PurchaseMaster).options(joinedload(PurchaseMaster.items)).all():
                for it in (m.items or []):
                    q = it.base_qty if it.base_qty is not None else it.qty
                    _add_mv(m.date, "Purchase Inward", m.invoice_number, it.product_id, q, 0.0, it.rate)

            for m in session.query(PurchaseReturnMaster).options(joinedload(PurchaseReturnMaster.items)).all():
                for it in (m.items or []):
                    q = it.base_qty if it.base_qty is not None else it.qty
                    _add_mv(m.date, "Purchase Return Out", m.return_number, it.product_id, 0.0, q, it.rate)

            for m in session.query(SalesMaster).options(joinedload(SalesMaster.items)).all():
                for it in (m.items or []):
                    q = it.base_qty if it.base_qty is not None else it.qty
                    _add_mv(m.date, "Sales Outward", m.invoice_number, it.product_id, 0.0, q, it.rate)

            for m in session.query(SalesReturnMaster).options(joinedload(SalesReturnMaster.items)).all():
                for it in (m.items or []):
                    q = it.base_qty if it.base_qty is not None else it.qty
                    _add_mv(m.date, "Sales Return In", m.return_number, it.product_id, q, 0.0, it.rate)

            for m in session.query(StockAdjustment).options(joinedload(StockAdjustment.items)).all():
                for it in (m.items or []):
                    dq = float(it.delta_qty or 0.0)
                    _add_mv(m.date, f"Audit ({m.reason})", m.adjustment_number, it.product_id, dq if dq > 0 else 0.0, -dq if dq < 0 else 0.0, it.rate)

            for m in session.query(ServiceJob).options(joinedload(ServiceJob.parts)).all():
                for it in (m.parts or []):
                    if it.product_id:
                        _add_mv(m.created_at, "Service Part Used", m.job_number, it.product_id, 0.0, it.qty, it.cost)

            for m in session.query(GodownTransfer).options(joinedload(GodownTransfer.items)).all():
                for it in (m.items or []):
                    q = it.base_qty if it.base_qty is not None else it.qty
                    _add_mv(m.date, f"Godown Xfer ({m.from_name}->{m.to_name})", m.transfer_number, it.product_id, 0.0, 0.0, 0.0)

            movements.sort(key=lambda x: x["date"])

            running = {}
            display_rows = []
            for mv in movements:
                pid = mv["pid"]
                running[pid] = running.get(pid, 0.0) + mv["in"] - mv["out"]
                if f_dt <= mv["date"] <= t_dt:
                    p_obj = prod_map.get(pid)
                    p_name = p_obj.name if p_obj else f"Product #{pid}"
                    display_rows.append((mv, p_name, running[pid]))

            display_rows.reverse()
            self.stock_ledger_table.setRowCount(len(display_rows))
            for i, (mv, p_name, run_q) in enumerate(display_rows):
                self.stock_ledger_table.setItem(i, 0, QTableWidgetItem(mv["date"].strftime("%Y-%m-%d")))
                self.stock_ledger_table.setItem(i, 1, QTableWidgetItem(mv["type"]))
                self.stock_ledger_table.setItem(i, 2, QTableWidgetItem(mv["ref"]))
                self.stock_ledger_table.setItem(i, 3, QTableWidgetItem(p_name))
                in_it = QTableWidgetItem(f"+{mv['in']:.2f}" if mv["in"] else "-")
                in_it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if mv["in"]:
                    in_it.setForeground(QColor("#15803d"))
                out_it = QTableWidgetItem(f"-{mv['out']:.2f}" if mv["out"] else "-")
                out_it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if mv["out"]:
                    out_it.setForeground(QColor("#dc2626"))
                r_it = QTableWidgetItem(format_inr(mv["rate"]) if mv["rate"] else "-")
                r_it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                bal_it = QTableWidgetItem(f"{run_q:.2f}")
                bal_it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.stock_ledger_table.setItem(i, 4, in_it)
                self.stock_ledger_table.setItem(i, 5, out_it)
                self.stock_ledger_table.setItem(i, 6, r_it)
                self.stock_ledger_table.setItem(i, 7, bal_it)

            if sel_pid is not None and sel_pid in prod_map:
                p_o = prod_map[sel_pid]
                val = max(p_o.stock_qty or 0.0, 0.0) * (p_o.cost_price or 0.0)
            else:
                val = sum(max(p.stock_qty or 0.0, 0.0) * (p.cost_price or 0.0) for p in products)
            self.sl_summary_lbl.setText(f"Movements: {len(display_rows)} | Stock Valuation: ₹{format_inr(val)}")
        finally:
            session.close()

# Helper function
def func_sum(column):
    from sqlalchemy import func
    return func.sum(column)


class ProductDrillDownDialog(QDialog):
    def __init__(self, product_id, interest_rate, parent=None):
        super().__init__(parent)
        self.product_id = product_id
        self.interest_rate = interest_rate
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle("Product Profitability & Investment Drill-Down")
        self.resize(950, 650)
        self.setStyleSheet("""
            QDialog {
                background-color: #ffffff;
                color: #0f172a;
            }
            QLabel {
                color: #0f172a;
            }
            QTableWidget {
                background-color: #ffffff;
                gridline-color: #f1f5f9;
                color: #0f172a;
                border: 1px solid #e2e8f0;
            }
            QTableWidget::item {
                padding: 7px;
            }
            QHeaderView::section {
                background-color: #f4faee;
                color: #334155;
                padding: 8px;
                border: none;
                border-bottom: 2px solid #e2e8f0;
                font-weight: bold;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        # Title Label
        self.title_label = QLabel("<b>Product Performance Details</b>")
        self.title_label.setStyleSheet("font-size: 16px; color: #6366f1; font-weight: bold;")
        layout.addWidget(self.title_label)

        # 1. KPI cards layout
        kpi_layout = QGridLayout()
        kpi_layout.setSpacing(12)

        def make_kpi_card(title, value_lbl, border_color="#3b82f6"):
            card = QFrame()
            card.setStyleSheet(f"""
                QFrame {{
                    background-color: #ffffff;
                    border: 1.5px solid #e2e8f0;
                    border-left: 5px solid {border_color};
                    border-radius: 14px;
                }}
                QFrame:hover {{
                    background-color: #fbfdf9;
                    border: 1.5px solid {border_color};
                    border-left: 5px solid {border_color};
                }}
            """)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(14, 10, 14, 10)
            card_layout.setSpacing(4)
            lbl_title = QLabel(title)
            lbl_title.setStyleSheet("color: #64748b; font-size: 11px; font-weight: bold; text-transform: uppercase; border: none; background: transparent;")
            value_lbl.setStyleSheet("color: #0f172a; font-size: 18px; font-weight: 800; border: none; background: transparent;")
            card_layout.addWidget(lbl_title)
            card_layout.addWidget(value_lbl)
            return card

        self.kpi_stock = QLabel("0")
        self.kpi_avg_days = QLabel("0 Days")
        self.kpi_profit = QLabel("₹0.00")
        self.kpi_interest = QLabel("₹0.00")
        self.kpi_net = QLabel("₹0.00")

        try:
            from styles import get_theme_palette
            hist_primary = get_theme_palette().get("primary", "#8fd53b")
        except Exception:
            hist_primary = "#8fd53b"

        kpi_layout.addWidget(make_kpi_card("Current Stock", self.kpi_stock, "#0284c7"), 0, 0)
        kpi_layout.addWidget(make_kpi_card("Avg Days in Stock", self.kpi_avg_days, "#f59e0b"), 0, 1)
        kpi_layout.addWidget(make_kpi_card("Total Profit Generated", self.kpi_profit, hist_primary), 0, 2)
        kpi_layout.addWidget(make_kpi_card("Total Interest Cost", self.kpi_interest, "#ef4444"), 0, 3)
        kpi_layout.addWidget(make_kpi_card("Net Contribution", self.kpi_net, "#8b5cf6"), 0, 4)

        layout.addLayout(kpi_layout)

        # 2. Tabs for histories
        self.history_tabs = QTabWidget()
        
        # Purchases tab
        self.purchases_tab = QWidget()
        pur_tab_layout = QVBoxLayout(self.purchases_tab)
        pur_tab_layout.setContentsMargins(5, 10, 5, 5)
        self.purchase_table = QTableWidget()
        self.purchase_table.setColumnCount(6)
        self.purchase_table.setHorizontalHeaderLabels(["Invoice #", "Date", "Supplier", "Qty", "Rate (₹)", "Total (₹)"])
        self.purchase_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.purchase_table.verticalHeader().setVisible(False)
        pur_tab_layout.addWidget(self.purchase_table)
        self.history_tabs.addTab(self.purchases_tab, "Purchase Lot History")

        # Sales tab
        self.sales_tab = QWidget()
        sales_tab_layout = QVBoxLayout(self.sales_tab)
        sales_tab_layout.setContentsMargins(5, 10, 5, 5)
        self.sales_table = QTableWidget()
        self.sales_table.setColumnCount(7)
        self.sales_table.setHorizontalHeaderLabels(["Invoice #", "Date", "Customer", "Qty", "Rate (₹)", "Discount (₹)", "Total (₹)"])
        self.sales_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.sales_table.verticalHeader().setVisible(False)
        sales_tab_layout.addWidget(self.sales_table)
        self.history_tabs.addTab(self.sales_tab, "Sales History")

        layout.addWidget(self.history_tabs)

        # Close button
        btn_box = QDialogButtonBox(QDialogButtonBox.Ok)
        btn_box.accepted.connect(self.accept)
        layout.addWidget(btn_box)

        self.load_data()

    def load_data(self):
        import traceback
        session = Session()
        try:
            product = session.query(Product).get(self.product_id)
            if not product:
                self.title_label.setText("Product Not Found")
                return

            bm = getattr(product, 'brand_model', None) or getattr(product, 'brand', '') or ''
            self.title_label.setText(f"<b>{product.name}</b>" + (f" ({bm})" if bm else ""))

            # 1. FIFO calculations for this product to get summary statistics
            purchases = session.query(
                PurchaseItem.qty,
                PurchaseItem.rate,
                PurchaseMaster.date,
                Supplier.name,
                PurchaseMaster.id.label('purchase_id')
            ).select_from(PurchaseItem).join(PurchaseMaster).join(Supplier).filter(PurchaseItem.product_id == product.id).order_by(PurchaseMaster.date.asc(), PurchaseItem.id.asc()).all()

            purchase_returns = session.query(
                PurchaseReturnItem.qty,
                PurchaseReturnMaster.purchase_id
            ).join(PurchaseReturnMaster).filter(PurchaseReturnItem.product_id == product.id).all()

            pur_ret_map = {}
            for pr in purchase_returns:
                pur_ret_map[pr.purchase_id] = pur_ret_map.get(pr.purchase_id, 0) + pr.qty

            pur_lots = []
            for pur in purchases:
                ret_qty = pur_ret_map.get(pur.purchase_id, 0)
                available_qty = pur.qty
                if ret_qty > 0:
                    deducted = min(available_qty, ret_qty)
                    available_qty -= deducted
                    pur_ret_map[pur.purchase_id] -= deducted
                if available_qty > 0:
                    pur_lots.append({
                        "qty": available_qty,
                        "price": pur.rate,
                        "date": pur.date,
                        "supplier": pur.name,
                        "purchase_id": pur.purchase_id
                    })

            sales = session.query(
                SalesItem.qty,
                SalesItem.rate,
                SalesItem.discount,
                SalesMaster.date,
                SalesMaster.id.label('sales_id')
            ).select_from(SalesItem).join(SalesMaster).filter(SalesItem.product_id == product.id).order_by(SalesMaster.date.asc(), SalesItem.id.asc()).all()

            sales_returns = session.query(
                SalesReturnItem.qty,
                SalesReturnMaster.sales_id
            ).join(SalesReturnMaster).filter(SalesReturnItem.product_id == product.id).all()

            sales_ret_map = {}
            for sr in sales_returns:
                sales_ret_map[sr.sales_id] = sales_ret_map.get(sr.sales_id, 0) + sr.qty

            sale_lots = []
            for s in sales:
                ret_qty = sales_ret_map.get(s.sales_id, 0)
                available_qty = s.qty
                if ret_qty > 0:
                    deducted = min(available_qty, ret_qty)
                    available_qty -= deducted
                    sales_ret_map[s.sales_id] -= deducted
                if available_qty > 0:
                    net_rate = s.rate - (s.discount / s.qty) if s.qty > 0 else s.rate
                    sale_lots.append({
                        "qty": available_qty,
                        "price": net_rate,
                        "date": s.date,
                        "sales_id": s.sales_id
                    })

            matched_rows = []
            pur_idx = 0
            sale_idx = 0
            for lot in pur_lots:
                lot["remaining"] = lot["qty"]
            for slot in sale_lots:
                slot["remaining"] = slot["qty"]

            today = datetime.date.today()

            while sale_idx < len(sale_lots):
                slot = sale_lots[sale_idx]
                if slot["remaining"] <= 0:
                    sale_idx += 1
                    continue
                if pur_idx >= len(pur_lots):
                    qty_to_match = slot["remaining"]
                    matched_rows.append({
                        "days": 0, "qty": qty_to_match,
                        "purchase_price": product.purchase_price, "sale_price": slot["price"],
                        "status": "sold"
                    })
                    slot["remaining"] = 0
                    sale_idx += 1
                    continue

                lot = pur_lots[pur_idx]
                if lot["remaining"] <= 0:
                    pur_idx += 1
                    continue

                qty_to_match = min(lot["remaining"], slot["remaining"])
                days = (slot["date"] - lot["date"]).days
                matched_rows.append({
                    "days": max(0, days), "qty": qty_to_match,
                    "purchase_price": lot["price"], "sale_price": slot["price"],
                    "status": "sold"
                })
                lot["remaining"] -= qty_to_match
                slot["remaining"] -= qty_to_match

            for lot in pur_lots:
                if lot["remaining"] > 0:
                    days = (today - lot["date"]).days
                    matched_rows.append({
                        "days": max(0, days), "qty": lot["remaining"],
                        "purchase_price": lot["price"], "sale_price": 0.0,
                        "status": "unsold"
                    })

            tot_purchase_val = 0.0
            tot_sales_val = 0.0
            tot_gross_profit = 0.0
            tot_interest_cost = 0.0
            tot_net_profit = 0.0
            tot_days = 0
            tot_qty = 0

            for r in matched_rows:
                q = r["qty"]
                pur_price = r["purchase_price"]
                sale_price = r["sale_price"]
                d = r["days"]
                
                if r["status"] == "sold":
                    gp = (sale_price - pur_price) * q
                else:
                    gp = 0.0
                    
                interest = (pur_price * self.interest_rate * d) / 36500.0 * q
                net = gp - interest
                
                tot_purchase_val += pur_price * q
                tot_sales_val += sale_price * q
                tot_gross_profit += gp
                tot_interest_cost += interest
                tot_net_profit += net
                tot_days += d * q
                tot_qty += q

            avg_days = tot_days / tot_qty if tot_qty > 0 else 0.0
            current_stock = product.stock_qty

            self.kpi_stock.setText(format_product_stock(product, session))
            self.kpi_avg_days.setText(f"{avg_days:.1f} Days")
            self.kpi_profit.setText(f"₹{format_inr(tot_gross_profit)}")
            self.kpi_interest.setText(f"₹{format_inr(tot_interest_cost)}")
            self.kpi_net.setText(f"₹{format_inr(tot_net_profit)}")

            # 2. Populate Purchase Lot History Table
            db_purchases = session.query(
                PurchaseMaster.invoice_number,
                PurchaseMaster.date,
                Supplier.name,
                PurchaseItem.qty,
                PurchaseItem.rate
            ).select_from(PurchaseItem).join(PurchaseMaster).join(Supplier).filter(PurchaseItem.product_id == product.id).order_by(PurchaseMaster.date.desc()).all()

            self.purchase_table.setRowCount(len(db_purchases))
            for i, p_info in enumerate(db_purchases):
                pdate_str = p_info.date.strftime("%Y-%m-%d") if isinstance(p_info.date, datetime.date) else str(p_info.date)
                qty_val = p_info.qty
                rate_val = p_info.rate
                total_val = qty_val * rate_val

                self.purchase_table.setItem(i, 0, QTableWidgetItem(p_info.invoice_number))
                self.purchase_table.setItem(i, 1, QTableWidgetItem(pdate_str))
                self.purchase_table.setItem(i, 2, QTableWidgetItem(p_info.name))
                self.purchase_table.setItem(i, 3, QTableWidgetItem(str(qty_val)))
                self.purchase_table.setItem(i, 4, QTableWidgetItem(f"{format_inr(rate_val)}"))
                self.purchase_table.setItem(i, 5, QTableWidgetItem(f"{format_inr(total_val)}"))

            # 3. Populate Sales History Table
            db_sales = session.query(
                SalesMaster.invoice_number,
                SalesMaster.date,
                Customer.name,
                SalesItem.qty,
                SalesItem.rate,
                SalesItem.discount
            ).select_from(SalesItem).join(SalesMaster).join(Customer).filter(SalesItem.product_id == product.id).order_by(SalesMaster.date.desc()).all()

            self.sales_table.setRowCount(len(db_sales))
            for i, s_info in enumerate(db_sales):
                sdate_str = s_info.date.strftime("%Y-%m-%d") if isinstance(s_info.date, datetime.date) else str(s_info.date)
                qty_val = s_info.qty
                rate_val = s_info.rate
                discount_val = s_info.discount
                total_val = (qty_val * rate_val) - discount_val

                self.sales_table.setItem(i, 0, QTableWidgetItem(s_info.invoice_number))
                self.sales_table.setItem(i, 1, QTableWidgetItem(sdate_str))
                self.sales_table.setItem(i, 2, QTableWidgetItem(s_info.name))
                self.sales_table.setItem(i, 3, QTableWidgetItem(str(qty_val)))
                self.sales_table.setItem(i, 4, QTableWidgetItem(f"{format_inr(rate_val)}"))
                self.sales_table.setItem(i, 5, QTableWidgetItem(f"{format_inr(discount_val)}"))
                self.sales_table.setItem(i, 6, QTableWidgetItem(f"{format_inr(total_val)}"))

        except Exception as e:
            print(f"Error loading drill-down data: {e}")
        finally:
            session.close()



