import datetime
import os
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QComboBox, 
                             QDateEdit, QDoubleSpinBox, QPushButton, QTableWidget, QTableWidgetItem, 
                             QHeaderView, QMessageBox, QFrame, QFormLayout, QTabWidget, QDialog, QDialogButtonBox,
                             QStackedWidget, QGridLayout)
from PySide6.QtCore import Qt, QDate
from utils.formatters import format_inr
from database import Session, Setting
from sqlalchemy import func
from models import Payment, Customer, Supplier, BankAccount, CashTransaction, BankTransaction, FundTransfer, DirectTransaction
from utils.pdf_generator import generate_payment_pdf
from utils.ui_helpers import enable_quick_add_auto_select, AutoClearSearchableComboBox

class PaymentsView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        # Tabs for operations
        self.tabs = QTabWidget()
        
        # 1. Customer Collections Tab
        self.cust_tab = QWidget()
        self.setup_cust_tab()
        self.tabs.addTab(self.cust_tab, "Customer Collections")

        # 2. Supplier Payments Tab
        self.supp_tab = QWidget()
        self.setup_supp_tab()
        self.tabs.addTab(self.supp_tab, "Supplier Payments")

        # 3. Transaction History Tab
        self.history_tab = QWidget()
        self.setup_history_tab()
        self.tabs.addTab(self.history_tab, "Payment Ledgers History")

        # 4. Fund Transfer Tab
        self.transfer_tab = QWidget()
        self.setup_transfer_tab()
        self.tabs.addTab(self.transfer_tab, "Fund Transfer")

        # 5. Direct Transactions Tab
        self.direct_tab = QWidget()
        self.setup_direct_tab()
        self.tabs.addTab(self.direct_tab, "Direct Transactions")

        layout.addWidget(self.tabs)

    def setup_cust_tab(self):
        # Vertical stacked layout: Top = Receive Customer Outstanding, Bottom = Pending Invoices & Ledger Helper
        layout = QVBoxLayout(self.cust_tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Top Block: Receive Customer Outstanding Card
        form_frame = QFrame()
        form_frame.setProperty("class", "CardFrame")
        form_layout = QVBoxLayout(form_frame)
        form_layout.setContentsMargins(16, 12, 16, 14)
        form_layout.setSpacing(10)

        # Header Row: Title on Left, Outstanding Balance Badge on Right
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("Receive Customer Outstanding")
        lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #0f172a;")
        header_row.addWidget(lbl)
        header_row.addStretch()

        self.c_outstanding_lbl = QLabel("Current Outstanding: ₹0.00")
        self.c_outstanding_lbl.setStyleSheet("""
            font-size: 13px;
            font-weight: bold;
            color: #d97706;
            background-color: #fffbeb;
            border: 1px solid #fde68a;
            border-radius: 6px;
            padding: 4px 12px;
        """)
        header_row.addWidget(self.c_outstanding_lbl)
        form_layout.addLayout(header_row)

        # Customer selector & Add button
        self.c_customer_combo = AutoClearSearchableComboBox()
        self.c_customer_combo.currentTextChanged.connect(self.check_c_customer_match)
        if self.c_customer_combo.lineEdit():
            self.c_customer_combo.lineEdit().setPlaceholderText("Select or type customer name")
            self.c_customer_combo.lineEdit().textChanged.connect(self.check_c_customer_match)
        self.c_customer_combo.currentIndexChanged.connect(self.update_cust_outstanding_lbl)

        self.add_c_cust_btn = QPushButton("+")
        self.add_c_cust_btn.setToolTip("Add new customer")
        self.add_c_cust_btn.setProperty("class", "btn-quick-add")
        self.add_c_cust_btn.setFixedWidth(36)
        self.add_c_cust_btn.setStyleSheet("padding: 0px; font-size: 18px; font-weight: bold; text-align: center;")
        self.add_c_cust_btn.setCursor(Qt.PointingHandCursor)
        self.add_c_cust_btn.clicked.connect(self.handle_add_c_customer_click)
        self.add_c_cust_btn.hide()

        self.c_sales_combo = QComboBox()
        self.c_sales_combo.currentIndexChanged.connect(self.handle_cust_sales_selection)

        self.c_date = QDateEdit()
        self.c_date.setCalendarPopup(True)
        self.c_date.setDate(QDate.currentDate())

        self.c_amount = QDoubleSpinBox()
        self.c_amount.setRange(0.0, 9999999.0)
        self.c_amount.setValue(0.0)
        self.c_amount.setDecimals(2)
        self.c_amount.valueChanged.connect(self.update_cust_live_calc)

        self.c_mode = QComboBox()
        self.c_mode.addItems(["Cash", "Bank"])
        self.c_mode.currentTextChanged.connect(self.toggle_c_bank)

        self.c_bank = QComboBox()
        self.c_bank.setEnabled(False)

        self.c_remarks = QLineEdit()
        self.c_remarks.setPlaceholderText("Remarks (optional)")

        self.c_save_btn = QPushButton("Save Collection")
        self.c_save_btn.setProperty("class", "btn-success")
        self.c_save_btn.setFixedHeight(34)
        self.c_save_btn.setCursor(Qt.PointingHandCursor)
        self.c_save_btn.clicked.connect(self.save_customer_collection)

        # 4 Columns x 2 Rows Grid for Compact Top Block
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)

        def make_field(label_text, widget):
            w = QWidget()
            vl = QVBoxLayout(w)
            vl.setContentsMargins(0, 0, 0, 0)
            vl.setSpacing(4)
            lbl_f = QLabel(label_text)
            lbl_f.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #475569;")
            vl.addWidget(lbl_f)
            vl.addWidget(widget)
            return w

        # Customer widget
        cust_w = QWidget()
        cust_w_l = QHBoxLayout(cust_w)
        cust_w_l.setContentsMargins(0, 0, 0, 0)
        cust_w_l.setSpacing(6)
        cust_w_l.addWidget(self.c_customer_combo, 1)
        cust_w_l.addWidget(self.add_c_cust_btn)

        f_cust = make_field("Select Customer *", cust_w)
        f_sales = make_field("Collect Against Invoice / Job", self.c_sales_combo)
        f_date = make_field("Payment Date", self.c_date)
        f_amt = make_field("Amount Received (₹) *", self.c_amount)

        f_mode = make_field("Payment Mode", self.c_mode)
        f_bank = make_field("Select Bank Account", self.c_bank)
        f_rem = make_field("Remarks", self.c_remarks)

        # Save Button widget (aligned in Row 1, Col 3)
        btn_w = QWidget()
        btn_w_l = QVBoxLayout(btn_w)
        btn_w_l.setContentsMargins(0, 0, 0, 0)
        btn_w_l.setSpacing(4)
        lbl_spacer = QLabel(" ")
        lbl_spacer.setStyleSheet("font-size: 11.5px;")
        btn_w_l.addWidget(lbl_spacer)
        btn_w_l.addWidget(self.c_save_btn)

        grid.addWidget(f_cust, 0, 0)
        grid.addWidget(f_sales, 0, 1)
        grid.addWidget(f_date, 0, 2)
        grid.addWidget(f_amt, 0, 3)

        grid.addWidget(f_mode, 1, 0)
        grid.addWidget(f_bank, 1, 1)
        grid.addWidget(f_rem, 1, 2)
        grid.addWidget(btn_w, 1, 3)

        form_layout.addLayout(grid)
        layout.addWidget(form_frame)

        # Bottom Block: Helper Frame (Dynamic Customer Ledger & Invoice History Helper)
        self.cust_helper_frame = QFrame()
        self.cust_helper_frame.setProperty("class", "CardFrame")
        helper_layout = QVBoxLayout(self.cust_helper_frame)
        helper_layout.setContentsMargins(12, 12, 12, 12)
        helper_layout.setSpacing(10)

        self.cust_helper_stack = QStackedWidget()
        helper_layout.addWidget(self.cust_helper_stack)

        # Page 0: Welcome / Default Guidance Page
        self.setup_cust_welcome_page()

        # Page 1: Customer Pending Invoices & Jobs Page
        self.setup_cust_pending_page()

        # Page 2: Single Invoice / Job Payment Ledger Page
        self.setup_cust_bill_page()

        layout.addWidget(self.cust_helper_frame, 1)

    def setup_cust_welcome_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(16)

        title = QLabel("Customer Ledger Helper")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a;")
        layout.addWidget(title)

        info_box = QFrame()
        info_box.setStyleSheet("background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px;")
        ib_layout = QVBoxLayout(info_box)
        ib_layout.setSpacing(10)

        guide_header = QLabel("📌 How to use this ledger helper:")
        guide_header.setStyleSheet("font-size: 13.5px; font-weight: bold; color: #334155;")
        ib_layout.addWidget(guide_header)

        guide_txt = QLabel(
            "1. Select a Customer from the dropdown above to immediately inspect all their open sales invoices, repair service jobs, dates, and pending balances.\n\n"
            "2. Select an Invoice or Job in 'Collect Against Invoice / Job' (or click 'Collect' on any row) to drill down into that bill's complete collection ledger.\n\n"
            "3. Logging a collection automatically reduces the customer's outstanding balance and accurately records an entry in the Cash Drawer or Bank Book."
        )
        guide_txt.setWordWrap(True)
        guide_txt.setStyleSheet("color: #64748b; font-size: 13px; line-height: 22px;")
        ib_layout.addWidget(guide_txt)
        layout.addWidget(info_box)

        prompt_card = QFrame()
        prompt_card.setStyleSheet("background-color: #fffbeb; border: 1px dashed #fde68a; border-radius: 10px; padding: 20px;")
        pc_layout = QVBoxLayout(prompt_card)
        pc_layout.setAlignment(Qt.AlignCenter)
        
        prompt_lbl = QLabel("☝️ Select a customer above to view pending invoices, repair jobs, and collection history.")
        prompt_lbl.setAlignment(Qt.AlignCenter)
        prompt_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #b45309;")
        pc_layout.addWidget(prompt_lbl)

        layout.addWidget(prompt_card)
        layout.addStretch()
        self.cust_helper_stack.addWidget(page)

    def setup_cust_pending_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Header with Customer Title & KPI Chips
        header_bar = QHBoxLayout()
        header_bar.setContentsMargins(0, 0, 0, 0)
        header_bar.setSpacing(10)

        self.cust_pending_title = QLabel("Pending Invoices & Jobs")
        self.cust_pending_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a;")
        header_bar.addWidget(self.cust_pending_title)
        header_bar.addStretch()

        self.cust_pending_count_chip = QLabel("0 Receivables")
        self.cust_pending_count_chip.setStyleSheet("""
            background-color: #f1f5f9;
            color: #475569;
            font-size: 12px;
            font-weight: bold;
            padding: 4px 10px;
            border-radius: 6px;
            border: 1px solid #cbd5e1;
        """)
        header_bar.addWidget(self.cust_pending_count_chip)

        self.cust_pending_total_chip = QLabel("Total Due: ₹0.00")
        self.cust_pending_total_chip.setStyleSheet("""
            background-color: #fffbeb;
            color: #d97706;
            font-size: 12.5px;
            font-weight: bold;
            padding: 4px 12px;
            border-radius: 6px;
            border: 1px solid #fde68a;
        """)
        header_bar.addWidget(self.cust_pending_total_chip)
        layout.addLayout(header_bar)

        # Tab Widget: Pending Receivables / Past Collection Vouchers
        self.cust_pending_tab_widget = QTabWidget()
        
        # Tab 1: Pending Receivables
        pending_tab = QWidget()
        pt_layout = QVBoxLayout(pending_tab)
        pt_layout.setContentsMargins(4, 8, 4, 4)
        pt_layout.setSpacing(6)

        self.cust_pending_table = QTableWidget()
        self.cust_pending_table.setColumnCount(7)
        self.cust_pending_table.setHorizontalHeaderLabels([
            "Ref #", "Date", "Type", "Total (₹)", "Received (₹)", "Bal Due (₹)", "Action"
        ])
        header = self.cust_pending_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setSectionResizeMode(0, QHeaderView.Stretch) # Ref #
        header.setSectionResizeMode(1, QHeaderView.Fixed)   # Date
        header.setSectionResizeMode(2, QHeaderView.Fixed)   # Type
        header.setSectionResizeMode(3, QHeaderView.Fixed)   # Total
        header.setSectionResizeMode(4, QHeaderView.Fixed)   # Received
        header.setSectionResizeMode(5, QHeaderView.Fixed)   # Bal Due
        header.setSectionResizeMode(6, QHeaderView.Fixed)   # Action
        self.cust_pending_table.setColumnWidth(1, 110) # Date
        self.cust_pending_table.setColumnWidth(2, 95)  # Type
        self.cust_pending_table.setColumnWidth(3, 125) # Total
        self.cust_pending_table.setColumnWidth(4, 125) # Received
        self.cust_pending_table.setColumnWidth(5, 125) # Bal Due
        self.cust_pending_table.setColumnWidth(6, 110) # Action
        self.cust_pending_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.cust_pending_table.setSelectionMode(QTableWidget.SingleSelection)
        self.cust_pending_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.cust_pending_table.verticalHeader().setVisible(False)
        self.cust_pending_table.verticalHeader().setDefaultSectionSize(40)
        self.cust_pending_table.cellDoubleClicked.connect(self.handle_cust_pending_table_double_click)
        pt_layout.addWidget(self.cust_pending_table)

        tip_lbl = QLabel("💡 Double-click any row or click 'Collect' to select and drill into that bill's collection history ledger.")
        tip_lbl.setStyleSheet("color: #64748b; font-size: 11.5px; font-style: italic;")
        pt_layout.addWidget(tip_lbl)

        # No Pending Box (Hidden by default)
        self.cust_no_pending_box = QFrame()
        self.cust_no_pending_box.setStyleSheet("background-color: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 20px;")
        np_layout = QVBoxLayout(self.cust_no_pending_box)
        np_layout.setAlignment(Qt.AlignCenter)
        np_lbl = QLabel("✅ All invoices and repair jobs are fully settled! No pending receivables for this customer.")
        np_lbl.setStyleSheet("color: #16a34a; font-size: 13px; font-weight: bold;")
        np_layout.addWidget(np_lbl)
        pt_layout.addWidget(self.cust_no_pending_box)
        self.cust_no_pending_box.hide()

        self.cust_pending_tab_widget.addTab(pending_tab, "Pending Receivables")

        # Tab 2: Past Collection Vouchers History
        vouchers_tab = QWidget()
        vt_layout = QVBoxLayout(vouchers_tab)
        vt_layout.setContentsMargins(4, 8, 4, 4)
        vt_layout.setSpacing(6)

        self.cust_vouchers_table = QTableWidget()
        self.cust_vouchers_table.setColumnCount(6)
        self.cust_vouchers_table.setHorizontalHeaderLabels([
            "Receipt #", "Date", "Mode", "Amount (₹)", "Invoice / Job Reference", "Remarks"
        ])
        v_header = self.cust_vouchers_table.horizontalHeader()
        v_header.setSectionResizeMode(QHeaderView.Interactive)
        v_header.setSectionResizeMode(0, QHeaderView.Fixed)
        v_header.setSectionResizeMode(1, QHeaderView.Fixed)
        v_header.setSectionResizeMode(2, QHeaderView.Fixed)
        v_header.setSectionResizeMode(3, QHeaderView.Fixed)
        v_header.setSectionResizeMode(4, QHeaderView.Fixed)
        v_header.setSectionResizeMode(5, QHeaderView.Stretch)
        self.cust_vouchers_table.setColumnWidth(0, 110) # Receipt #
        self.cust_vouchers_table.setColumnWidth(1, 120) # Date
        self.cust_vouchers_table.setColumnWidth(2, 100) # Mode
        self.cust_vouchers_table.setColumnWidth(3, 140) # Amount (₹)
        self.cust_vouchers_table.setColumnWidth(4, 180) # Invoice / Job Reference
        self.cust_vouchers_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.cust_vouchers_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.cust_vouchers_table.verticalHeader().setVisible(False)
        self.cust_vouchers_table.verticalHeader().setDefaultSectionSize(36)
        vt_layout.addWidget(self.cust_vouchers_table)

        self.cust_pending_tab_widget.addTab(vouchers_tab, "Collection Receipts History")

        layout.addWidget(self.cust_pending_tab_widget)
        self.cust_helper_stack.addWidget(page)

    def setup_cust_bill_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Header with Back Button, Title & Status Badge
        header_bar = QHBoxLayout()
        header_bar.setContentsMargins(0, 0, 0, 0)
        header_bar.setSpacing(10)

        self.back_to_invoices_btn = QPushButton("← View All Pending Invoices")
        self.back_to_invoices_btn.setCursor(Qt.PointingHandCursor)
        self.back_to_invoices_btn.setStyleSheet("""
            QPushButton {
                background-color: #f1f5f9;
                color: #334155;
                font-size: 12px;
                font-weight: bold;
                padding: 6px 14px;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #e2e8f0;
                color: #0f172a;
            }
        """)
        self.back_to_invoices_btn.clicked.connect(lambda: self.c_sales_combo.setCurrentIndex(0))
        header_bar.addWidget(self.back_to_invoices_btn)

        self.cust_bill_title = QLabel("Invoice Payment Ledger")
        self.cust_bill_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a;")
        header_bar.addWidget(self.cust_bill_title)
        header_bar.addStretch()

        self.cust_bill_status_badge = QLabel("UNPAID")
        self.cust_bill_status_badge.setStyleSheet("""
            background-color: #fef2f2;
            color: #dc2626;
            font-size: 11.5px;
            font-weight: 800;
            padding: 4px 10px;
            border-radius: 6px;
            border: 1px solid #fecaca;
        """)
        header_bar.addWidget(self.cust_bill_status_badge)
        layout.addLayout(header_bar)

        # KPI Metric Cards Strip
        kpi_strip = QHBoxLayout()
        kpi_strip.setContentsMargins(0, 0, 0, 0)
        kpi_strip.setSpacing(10)

        def make_kpi(label_text, border_color="#e2e8f0", val_color="#0f172a"):
            card = QFrame()
            card.setStyleSheet(f"""
                QFrame {{
                    background-color: #ffffff;
                    border: 1px solid {border_color};
                    border-radius: 8px;
                }}
            """)
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(8, 6, 8, 6)
            c_layout.setSpacing(2)
            lbl = QLabel(label_text)
            lbl.setStyleSheet("font-size: 9px; font-weight: bold; color: #64748b; text-transform: uppercase; letter-spacing: 0.3px;")
            val = QLabel("-")
            val.setStyleSheet(f"font-size: 13px; font-weight: 800; color: {val_color};")
            c_layout.addWidget(lbl)
            c_layout.addWidget(val)
            return card, val

        c1, self.cust_kpi_date = make_kpi("INVOICE DATE", "#cbd5e1", "#334155")
        c2, self.cust_kpi_total = make_kpi("TOTAL BILL", "#cbd5e1", "#0f172a")
        c3, self.cust_kpi_paid = make_kpi("RECEIVED SO FAR", "#bbf7d0", "#16a34a")
        c4, self.cust_kpi_balance = make_kpi("BALANCE DUE", "#fde68a", "#d97706")

        kpi_strip.addWidget(c1)
        kpi_strip.addWidget(c2)
        kpi_strip.addWidget(c3)
        kpi_strip.addWidget(c4)
        layout.addLayout(kpi_strip)

        # Invoice Collection Ledger History Table
        ledger_title = QLabel("Payment & Settlement Ledger History")
        ledger_title.setStyleSheet("font-size: 13.5px; font-weight: bold; color: #334155; margin-top: 4px;")
        layout.addWidget(ledger_title)

        self.cust_bill_ledger_table = QTableWidget()
        self.cust_bill_ledger_table.setColumnCount(5)
        self.cust_bill_ledger_table.setHorizontalHeaderLabels([
            "Date", "Payment Ref / Type", "Mode", "Amount (₹)", "Remarks"
        ])
        b_header = self.cust_bill_ledger_table.horizontalHeader()
        b_header.setSectionResizeMode(QHeaderView.Interactive)
        b_header.setSectionResizeMode(0, QHeaderView.Fixed)
        b_header.setSectionResizeMode(1, QHeaderView.Fixed)
        b_header.setSectionResizeMode(2, QHeaderView.Fixed)
        b_header.setSectionResizeMode(3, QHeaderView.Fixed)
        b_header.setSectionResizeMode(4, QHeaderView.Stretch)
        self.cust_bill_ledger_table.setColumnWidth(0, 120) # Date
        self.cust_bill_ledger_table.setColumnWidth(1, 240) # Payment Ref / Type
        self.cust_bill_ledger_table.setColumnWidth(2, 110) # Mode
        self.cust_bill_ledger_table.setColumnWidth(3, 140) # Amount (₹)
        self.cust_bill_ledger_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.cust_bill_ledger_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.cust_bill_ledger_table.verticalHeader().setVisible(False)
        self.cust_bill_ledger_table.verticalHeader().setDefaultSectionSize(38)
        layout.addWidget(self.cust_bill_ledger_table)

        # Live Real-time Settlement Calculator Card
        self.cust_calc_card = QFrame()
        self.cust_calc_card.setStyleSheet("""
            QFrame {
                background-color: #f8fafc;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 10px 14px;
            }
        """)
        calc_layout = QHBoxLayout(self.cust_calc_card)
        calc_layout.setContentsMargins(0, 0, 0, 0)
        calc_layout.setSpacing(10)

        calc_icon = QLabel("⚡")
        calc_icon.setStyleSheet("font-size: 16px;")
        calc_layout.addWidget(calc_icon)

        self.cust_live_calc_lbl = QLabel("Enter amount above to preview settlement.")
        self.cust_live_calc_lbl.setStyleSheet("font-size: 12.5px; color: #334155; font-weight: 500;")
        calc_layout.addWidget(self.cust_live_calc_lbl, 1)

        layout.addWidget(self.cust_calc_card)
        self.cust_helper_stack.addWidget(page)

    def setup_supp_tab(self):
        # Vertical stacked layout: Top = Pay Supplier Outstanding, Bottom = Pending Bills & Ledger Helper
        layout = QVBoxLayout(self.supp_tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Top Block: Pay Supplier Outstanding Card
        form_frame = QFrame()
        form_frame.setProperty("class", "CardFrame")
        form_layout = QVBoxLayout(form_frame)
        form_layout.setContentsMargins(16, 12, 16, 14)
        form_layout.setSpacing(10)

        # Header Row: Title on Left, Outstanding Balance Badge on Right
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("Pay Supplier Outstanding")
        lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #0f172a;")
        header_row.addWidget(lbl)
        header_row.addStretch()

        self.s_outstanding_lbl = QLabel("Current Outstanding: ₹0.00")
        self.s_outstanding_lbl.setStyleSheet("""
            font-size: 13px;
            font-weight: bold;
            color: #dc2626;
            background-color: #fef2f2;
            border: 1px solid #fecaca;
            border-radius: 6px;
            padding: 4px 12px;
        """)
        header_row.addWidget(self.s_outstanding_lbl)
        form_layout.addLayout(header_row)

        # Supplier selector & Add button
        self.s_supplier_combo = AutoClearSearchableComboBox()
        self.s_supplier_combo.currentTextChanged.connect(self.check_s_supplier_match)
        if self.s_supplier_combo.lineEdit():
            self.s_supplier_combo.lineEdit().setPlaceholderText("Select or type supplier name")
            self.s_supplier_combo.lineEdit().textChanged.connect(self.check_s_supplier_match)
        self.s_supplier_combo.currentIndexChanged.connect(self.update_supp_outstanding_lbl)

        self.add_s_supp_btn = QPushButton("+")
        self.add_s_supp_btn.setToolTip("Add new supplier")
        self.add_s_supp_btn.setProperty("class", "btn-quick-add")
        self.add_s_supp_btn.setFixedWidth(36)
        self.add_s_supp_btn.setStyleSheet("padding: 0px; font-size: 18px; font-weight: bold; text-align: center;")
        self.add_s_supp_btn.setCursor(Qt.PointingHandCursor)
        self.add_s_supp_btn.clicked.connect(self.handle_add_s_supplier_click)
        self.add_s_supp_btn.hide()

        self.s_purchase_combo = QComboBox()
        self.s_purchase_combo.currentIndexChanged.connect(self.handle_supp_purchase_selection)

        self.s_date = QDateEdit()
        self.s_date.setCalendarPopup(True)
        self.s_date.setDate(QDate.currentDate())

        self.s_amount = QDoubleSpinBox()
        self.s_amount.setRange(0.0, 9999999.0)
        self.s_amount.setValue(0.0)
        self.s_amount.setDecimals(2)
        self.s_amount.valueChanged.connect(self.update_bill_live_calc)

        self.s_mode = QComboBox()
        self.s_mode.addItems(["Cash", "Bank"])
        self.s_mode.currentTextChanged.connect(self.toggle_s_bank)

        self.s_bank = QComboBox()
        self.s_bank.setEnabled(False)

        self.s_remarks = QLineEdit()
        self.s_remarks.setPlaceholderText("Remarks (optional)")

        self.s_save_btn = QPushButton("Save Payment")
        self.s_save_btn.setProperty("class", "btn-danger")
        self.s_save_btn.setFixedHeight(34)
        self.s_save_btn.setCursor(Qt.PointingHandCursor)
        self.s_save_btn.clicked.connect(self.save_supplier_payment)

        # 4 Columns x 2 Rows Grid for Compact Top Block
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)

        def make_field(label_text, widget):
            w = QWidget()
            vl = QVBoxLayout(w)
            vl.setContentsMargins(0, 0, 0, 0)
            vl.setSpacing(4)
            lbl_f = QLabel(label_text)
            lbl_f.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #475569;")
            vl.addWidget(lbl_f)
            vl.addWidget(widget)
            return w

        # Supplier field layout
        supp_w = QWidget()
        supp_w_l = QHBoxLayout(supp_w)
        supp_w_l.setContentsMargins(0, 0, 0, 0)
        supp_w_l.setSpacing(6)
        supp_w_l.addWidget(self.s_supplier_combo, 1)
        supp_w_l.addWidget(self.add_s_supp_btn)

        f_supp = make_field("Select Supplier *", supp_w)
        f_bill = make_field("Pay Against Bill", self.s_purchase_combo)
        f_date = make_field("Payment Date", self.s_date)
        f_amt = make_field("Amount Paid (₹) *", self.s_amount)

        f_mode = make_field("Payment Mode", self.s_mode)
        f_bank = make_field("Select Bank Account", self.s_bank)
        f_rem = make_field("Remarks", self.s_remarks)

        # Save button in Row 1, Col 3
        btn_w = QWidget()
        btn_w_l = QVBoxLayout(btn_w)
        btn_w_l.setContentsMargins(0, 0, 0, 0)
        btn_w_l.setSpacing(4)
        lbl_spacer = QLabel(" ")
        lbl_spacer.setStyleSheet("font-size: 11.5px;")
        btn_w_l.addWidget(lbl_spacer)
        btn_w_l.addWidget(self.s_save_btn)

        grid.addWidget(f_supp, 0, 0)
        grid.addWidget(f_bill, 0, 1)
        grid.addWidget(f_date, 0, 2)
        grid.addWidget(f_amt, 0, 3)

        grid.addWidget(f_mode, 1, 0)
        grid.addWidget(f_bank, 1, 1)
        grid.addWidget(f_rem, 1, 2)
        grid.addWidget(btn_w, 1, 3)

        form_layout.addLayout(grid)
        layout.addWidget(form_frame)

        # Bottom Block: Helper Frame (Dynamic Supplier Ledger & Bill History Helper)
        self.supp_helper_frame = QFrame()
        self.supp_helper_frame.setProperty("class", "CardFrame")
        helper_layout = QVBoxLayout(self.supp_helper_frame)
        helper_layout.setContentsMargins(12, 12, 12, 12)
        helper_layout.setSpacing(10)

        self.supp_helper_stack = QStackedWidget()
        helper_layout.addWidget(self.supp_helper_stack)

        # Page 0: Welcome / Default Guidance Page
        self.setup_supp_welcome_page()

        # Page 1: Supplier Pending Bills Page
        self.setup_supp_pending_page()

        # Page 2: Single Bill Payment Ledger Page
        self.setup_supp_bill_page()

        layout.addWidget(self.supp_helper_frame, 1)


    def setup_supp_welcome_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(16)

        title = QLabel("Supplier Ledger Helper")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a;")
        layout.addWidget(title)

        info_box = QFrame()
        info_box.setStyleSheet("background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px;")
        ib_layout = QVBoxLayout(info_box)
        ib_layout.setSpacing(10)

        guide_header = QLabel("📌 How to use this ledger helper:")
        guide_header.setStyleSheet("font-size: 13.5px; font-weight: bold; color: #334155;")
        ib_layout.addWidget(guide_header)

        guide_txt = QLabel(
            "1. Select a Supplier from the dropdown above to immediately inspect all their open bills, invoice dates, and pending balances.\n\n"
            "2. Select a Bill in 'Pay Against Bill' to drill down into that bill's complete payment ledger (initial down-payment, installment history, and live remaining balance).\n\n"
            "3. Logging a payment automatically reduces the supplier's outstanding balance and accurately records an entry in the Cash Drawer or Bank Book."
        )
        guide_txt.setWordWrap(True)
        guide_txt.setStyleSheet("color: #64748b; font-size: 13px; line-height: 22px;")
        ib_layout.addWidget(guide_txt)
        layout.addWidget(info_box)

        prompt_card = QFrame()
        prompt_card.setStyleSheet("background-color: #f0fdf4; border: 1px dashed #86efac; border-radius: 10px; padding: 20px;")
        pc_layout = QVBoxLayout(prompt_card)
        pc_layout.setAlignment(Qt.AlignCenter)
        
        prompt_lbl = QLabel("☝️ Select a supplier above to view pending bills and ledger history.")
        prompt_lbl.setAlignment(Qt.AlignCenter)
        prompt_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #166534;")
        pc_layout.addWidget(prompt_lbl)

        layout.addWidget(prompt_card)
        layout.addStretch()
        self.supp_helper_stack.addWidget(page)

    def setup_supp_pending_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Header with Supplier Title & KPI Chips
        header_bar = QHBoxLayout()
        header_bar.setContentsMargins(0, 0, 0, 0)
        header_bar.setSpacing(10)

        self.supp_pending_title = QLabel("Pending Bills")
        self.supp_pending_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a;")
        header_bar.addWidget(self.supp_pending_title)
        header_bar.addStretch()

        self.supp_pending_count_chip = QLabel("0 Bills")
        self.supp_pending_count_chip.setStyleSheet("""
            background-color: #f1f5f9;
            color: #475569;
            font-size: 12px;
            font-weight: bold;
            padding: 4px 10px;
            border-radius: 6px;
            border: 1px solid #cbd5e1;
        """)
        header_bar.addWidget(self.supp_pending_count_chip)

        self.supp_pending_total_chip = QLabel("Total Due: ₹0.00")
        self.supp_pending_total_chip.setStyleSheet("""
            background-color: #fef2f2;
            color: #dc2626;
            font-size: 12.5px;
            font-weight: bold;
            padding: 4px 12px;
            border-radius: 6px;
            border: 1px solid #fecaca;
        """)
        header_bar.addWidget(self.supp_pending_total_chip)
        layout.addLayout(header_bar)

        # Tab Widget: Pending Invoices / Past Payment Vouchers
        self.supp_pending_tab_widget = QTabWidget()
        
        # Tab 1: Pending Invoices
        pending_tab = QWidget()
        pt_layout = QVBoxLayout(pending_tab)
        pt_layout.setContentsMargins(4, 8, 4, 4)
        pt_layout.setSpacing(6)

        self.supp_pending_table = QTableWidget()
        self.supp_pending_table.setColumnCount(6)
        self.supp_pending_table.setHorizontalHeaderLabels([
            "Bill #", "Date", "Total (₹)", "Paid (₹)", "Bal Due (₹)", "Action"
        ])
        header = self.supp_pending_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        header.setSectionResizeMode(4, QHeaderView.Fixed)
        header.setSectionResizeMode(5, QHeaderView.Fixed)
        self.supp_pending_table.setColumnWidth(1, 120) # Date
        self.supp_pending_table.setColumnWidth(2, 140) # Total (₹)
        self.supp_pending_table.setColumnWidth(3, 130) # Paid (₹)
        self.supp_pending_table.setColumnWidth(4, 140) # Bal Due (₹)
        self.supp_pending_table.setColumnWidth(5, 110) # Action
        self.supp_pending_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.supp_pending_table.setSelectionMode(QTableWidget.SingleSelection)
        self.supp_pending_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.supp_pending_table.verticalHeader().setVisible(False)
        self.supp_pending_table.verticalHeader().setDefaultSectionSize(40)
        self.supp_pending_table.cellDoubleClicked.connect(self.handle_pending_row_double_clicked)
        pt_layout.addWidget(self.supp_pending_table)

        self.supp_no_pending_box = QFrame()
        self.supp_no_pending_box.setStyleSheet("background-color: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 18px;")
        snp_layout = QVBoxLayout(self.supp_no_pending_box)
        snp_layout.setAlignment(Qt.AlignCenter)
        snp_msg = QLabel("🎉 All bills settled! This supplier has no pending invoices.")
        snp_msg.setAlignment(Qt.AlignCenter)
        snp_msg.setStyleSheet("font-size: 14px; font-weight: bold; color: #166534;")
        snp_layout.addWidget(snp_msg)
        pt_layout.addWidget(self.supp_no_pending_box)
        self.supp_no_pending_box.hide()

        tip_lbl = QLabel("💡 Double-click any row or click 'Pay This Bill' to select and drill into that bill's payment history ledger.")
        tip_lbl.setStyleSheet("color: #64748b; font-size: 11.5px; font-style: italic;")
        pt_layout.addWidget(tip_lbl)

        self.supp_pending_tab_widget.addTab(pending_tab, "Pending Invoices")

        # Tab 2: Supplier Payment History Vouchers
        history_tab = QWidget()
        ht_layout = QVBoxLayout(history_tab)
        ht_layout.setContentsMargins(4, 8, 4, 4)
        ht_layout.setSpacing(6)

        self.supp_vouchers_table = QTableWidget()
        self.supp_vouchers_table.setColumnCount(6)
        self.supp_vouchers_table.setHorizontalHeaderLabels([
            "Voucher #", "Date", "Mode", "Amount (₹)", "Bill Reference", "Remarks"
        ])
        v_header = self.supp_vouchers_table.horizontalHeader()
        v_header.setSectionResizeMode(QHeaderView.Interactive)
        v_header.setSectionResizeMode(0, QHeaderView.Fixed)
        v_header.setSectionResizeMode(1, QHeaderView.Fixed)
        v_header.setSectionResizeMode(2, QHeaderView.Fixed)
        v_header.setSectionResizeMode(3, QHeaderView.Fixed)
        v_header.setSectionResizeMode(4, QHeaderView.Fixed)
        v_header.setSectionResizeMode(5, QHeaderView.Stretch)
        self.supp_vouchers_table.setColumnWidth(0, 110) # Voucher #
        self.supp_vouchers_table.setColumnWidth(1, 120) # Date
        self.supp_vouchers_table.setColumnWidth(2, 100) # Mode
        self.supp_vouchers_table.setColumnWidth(3, 140) # Amount (₹)
        self.supp_vouchers_table.setColumnWidth(4, 160) # Bill Reference
        self.supp_vouchers_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.supp_vouchers_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.supp_vouchers_table.verticalHeader().setVisible(False)
        self.supp_vouchers_table.verticalHeader().setDefaultSectionSize(38)
        ht_layout.addWidget(self.supp_vouchers_table)

        self.supp_pending_tab_widget.addTab(history_tab, "Payment Vouchers History")

        layout.addWidget(self.supp_pending_tab_widget)
        self.supp_helper_stack.addWidget(page)

    def setup_supp_bill_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Header with Back button and Bill Title
        header_bar = QHBoxLayout()
        header_bar.setContentsMargins(0, 0, 0, 0)
        header_bar.setSpacing(10)

        self.back_to_bills_btn = QPushButton("← View All Pending Bills")
        self.back_to_bills_btn.setCursor(Qt.PointingHandCursor)
        self.back_to_bills_btn.setStyleSheet("""
            QPushButton {
                background-color: #f1f5f9;
                color: #334155;
                font-size: 12px;
                font-weight: bold;
                padding: 6px 14px;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #e2e8f0;
                color: #0f172a;
            }
        """)
        self.back_to_bills_btn.clicked.connect(lambda: self.s_purchase_combo.setCurrentIndex(0))
        header_bar.addWidget(self.back_to_bills_btn)

        self.supp_bill_title = QLabel("Bill Payment Ledger")
        self.supp_bill_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a;")
        header_bar.addWidget(self.supp_bill_title)
        header_bar.addStretch()

        self.bill_status_badge = QLabel("UNPAID")
        self.bill_status_badge.setStyleSheet("""
            background-color: #fef2f2;
            color: #dc2626;
            font-size: 11.5px;
            font-weight: 800;
            padding: 4px 10px;
            border-radius: 6px;
            border: 1px solid #fecaca;
        """)
        header_bar.addWidget(self.bill_status_badge)
        layout.addLayout(header_bar)

        # KPI Metric Cards Strip
        kpi_strip = QHBoxLayout()
        kpi_strip.setContentsMargins(0, 0, 0, 0)
        kpi_strip.setSpacing(10)

        def make_kpi(label_text, border_color="#e2e8f0", val_color="#0f172a"):
            card = QFrame()
            card.setStyleSheet(f"""
                QFrame {{
                    background-color: #ffffff;
                    border: 1px solid {border_color};
                    border-radius: 8px;
                }}
            """)
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(8, 6, 8, 6)
            c_layout.setSpacing(2)
            lbl = QLabel(label_text)
            lbl.setStyleSheet("font-size: 9px; font-weight: bold; color: #64748b; text-transform: uppercase; letter-spacing: 0.3px;")
            val = QLabel("-")
            val.setStyleSheet(f"font-size: 13px; font-weight: 800; color: {val_color};")
            c_layout.addWidget(lbl)
            c_layout.addWidget(val)
            return card, val

        c1, self.bill_kpi_date = make_kpi("INVOICE DATE", "#cbd5e1", "#334155")
        c2, self.bill_kpi_total = make_kpi("TOTAL BILL", "#cbd5e1", "#0f172a")
        c3, self.bill_kpi_paid = make_kpi("PAID SO FAR", "#bbf7d0", "#16a34a")
        c4, self.bill_kpi_balance = make_kpi("BALANCE DUE", "#fecaca", "#dc2626")

        kpi_strip.addWidget(c1)
        kpi_strip.addWidget(c2)
        kpi_strip.addWidget(c3)
        kpi_strip.addWidget(c4)
        layout.addLayout(kpi_strip)

        # Bill Payment Ledger History Table
        ledger_title = QLabel("Payment & Settlement Ledger History")
        ledger_title.setStyleSheet("font-size: 13.5px; font-weight: bold; color: #334155; margin-top: 4px;")
        layout.addWidget(ledger_title)

        self.supp_bill_ledger_table = QTableWidget()
        self.supp_bill_ledger_table.setColumnCount(5)
        self.supp_bill_ledger_table.setHorizontalHeaderLabels([
            "Date", "Payment Ref / Type", "Mode", "Amount (₹)", "Remarks"
        ])
        b_header = self.supp_bill_ledger_table.horizontalHeader()
        b_header.setSectionResizeMode(QHeaderView.Interactive)
        b_header.setSectionResizeMode(0, QHeaderView.Fixed)
        b_header.setSectionResizeMode(1, QHeaderView.Fixed)
        b_header.setSectionResizeMode(2, QHeaderView.Fixed)
        b_header.setSectionResizeMode(3, QHeaderView.Fixed)
        b_header.setSectionResizeMode(4, QHeaderView.Stretch)
        self.supp_bill_ledger_table.setColumnWidth(0, 120) # Date
        self.supp_bill_ledger_table.setColumnWidth(1, 240) # Payment Ref / Type
        self.supp_bill_ledger_table.setColumnWidth(2, 110) # Mode
        self.supp_bill_ledger_table.setColumnWidth(3, 140) # Amount (₹)
        self.supp_bill_ledger_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.supp_bill_ledger_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.supp_bill_ledger_table.verticalHeader().setVisible(False)
        self.supp_bill_ledger_table.verticalHeader().setDefaultSectionSize(38)
        layout.addWidget(self.supp_bill_ledger_table)

        # Live Real-time Settlement Calculator Card
        self.bill_calc_card = QFrame()
        self.bill_calc_card.setStyleSheet("""
            QFrame {
                background-color: #f8fafc;
                border: 1px solid #e2e8f0;
                border-radius: 8px;
                padding: 10px 14px;
            }
        """)
        calc_layout = QHBoxLayout(self.bill_calc_card)
        calc_layout.setContentsMargins(0, 0, 0, 0)
        calc_layout.setSpacing(10)

        calc_icon = QLabel("⚡")
        calc_icon.setStyleSheet("font-size: 16px;")
        calc_layout.addWidget(calc_icon)

        self.bill_live_calc_lbl = QLabel("Enter amount above to preview settlement.")
        self.bill_live_calc_lbl.setStyleSheet("font-size: 12.5px; color: #334155; font-weight: 500;")
        calc_layout.addWidget(self.bill_live_calc_lbl, 1)

        layout.addWidget(self.bill_calc_card)
        self.supp_helper_stack.addWidget(page)

    def setup_history_tab(self):
        layout = QVBoxLayout(self.history_tab)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(12)

        self.history_table = QTableWidget()
        self.history_table.setColumnCount(8)
        self.history_table.setHorizontalHeaderLabels([
            "ID", "Date", "Party Type", "Party Name", "Amount (₹)", "Payment Mode", "Remarks", "Actions"
        ])
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.history_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        
        # Consistent sizing for columns
        self.history_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self.history_table.setColumnWidth(4, 110)
        self.history_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Fixed)
        self.history_table.setColumnWidth(5, 120)
        
        # Actions column for View, Print, Delete
        self.history_table.horizontalHeader().setSectionResizeMode(7, QHeaderView.Fixed)
        self.history_table.setColumnWidth(7, 200)
        
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.verticalHeader().setDefaultSectionSize(54)
        layout.addWidget(self.history_table)

        # Lazy loading state
        self.history_offset = 0
        self.has_more_history = True
        self.history_table.verticalScrollBar().valueChanged.connect(self.handle_history_scroll)

    def toggle_c_bank(self, mode):
        self.c_bank.setEnabled(mode == "Bank")

    def toggle_s_bank(self, mode):
        self.s_bank.setEnabled(mode == "Bank")

    def setup_transfer_tab(self):
        # Vertical stacked layout: Top = New Fund Transfer, Bottom = Transfer Log
        layout = QVBoxLayout(self.transfer_tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Top Block: Form Card
        form_frame = QFrame()
        form_frame.setProperty("class", "CardFrame")
        form_layout = QVBoxLayout(form_frame)
        form_layout.setContentsMargins(16, 12, 16, 14)
        form_layout.setSpacing(10)

        # Header Row
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("New Fund Transfer")
        lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #0f172a;")
        header_row.addWidget(lbl)
        header_row.addStretch()
        form_layout.addLayout(header_row)

        self.t_date = QDateEdit()
        self.t_date.setCalendarPopup(True)
        self.t_date.setDate(QDate.currentDate())

        self.t_from = QComboBox()
        self.t_to = QComboBox()
        self.t_from.currentIndexChanged.connect(self.handle_transfer_source_change)

        self.t_amount = QDoubleSpinBox()
        self.t_amount.setRange(0.0, 9999999.0)
        self.t_amount.setValue(0.0)
        self.t_amount.setDecimals(2)

        self.t_remarks = QLineEdit()
        self.t_remarks.setPlaceholderText("Transfer remarks (optional)")

        self.t_save_btn = QPushButton("Execute Transfer")
        self.t_save_btn.setProperty("class", "btn-success")
        self.t_save_btn.setFixedHeight(34)
        self.t_save_btn.setCursor(Qt.PointingHandCursor)
        self.t_save_btn.clicked.connect(self.save_fund_transfer)

        # Grid layout for inputs (4 Columns x 2 Rows)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)

        def make_field(label_text, widget):
            w = QWidget()
            vl = QVBoxLayout(w)
            vl.setContentsMargins(0, 0, 0, 0)
            vl.setSpacing(4)
            lbl_f = QLabel(label_text)
            lbl_f.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #475569;")
            vl.addWidget(lbl_f)
            vl.addWidget(widget)
            return w

        f_date = make_field("Transfer Date", self.t_date)
        f_from = make_field("Transfer From *", self.t_from)
        f_to = make_field("Transfer To *", self.t_to)
        f_amt = make_field("Amount (₹) *", self.t_amount)
        f_rem = make_field("Remarks", self.t_remarks)

        btn_w = QWidget()
        btn_w_l = QVBoxLayout(btn_w)
        btn_w_l.setContentsMargins(0, 0, 0, 0)
        btn_w_l.setSpacing(4)
        lbl_spacer = QLabel(" ")
        lbl_spacer.setStyleSheet("font-size: 11.5px;")
        btn_w_l.addWidget(lbl_spacer)
        btn_w_l.addWidget(self.t_save_btn)

        grid.addWidget(f_date, 0, 0)
        grid.addWidget(f_from, 0, 1)
        grid.addWidget(f_to, 0, 2)
        grid.addWidget(f_amt, 0, 3)

        grid.addWidget(f_rem, 1, 0, 1, 3)
        grid.addWidget(btn_w, 1, 3)

        form_layout.addLayout(grid)
        layout.addWidget(form_frame)

        # Bottom Card: Transfer History Table
        history_frame = QFrame()
        history_frame.setProperty("class", "CardFrame")
        history_layout = QVBoxLayout(history_frame)
        history_layout.setContentsMargins(16, 12, 16, 14)
        history_layout.setSpacing(10)
        
        history_title = QLabel("Transfer Log")
        history_title.setStyleSheet("font-size: 15px; font-weight: bold; color: #0f172a;")
        history_layout.addWidget(history_title)

        self.transfer_table = QTableWidget()
        self.transfer_table.setColumnCount(6)
        self.transfer_table.setHorizontalHeaderLabels([
            "ID", "Date", "From", "To", "Amount (₹)", "Actions"
        ])
        self.transfer_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.transfer_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.transfer_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Fixed)
        self.transfer_table.setColumnWidth(5, 120)
        self.transfer_table.verticalHeader().setVisible(False)
        self.transfer_table.verticalHeader().setDefaultSectionSize(48)
        history_layout.addWidget(self.transfer_table)

        # Lazy loading state
        self.transfer_offset = 0
        self.has_more_transfers = True
        self.transfer_table.verticalScrollBar().valueChanged.connect(self.handle_transfer_scroll)

        layout.addWidget(history_frame, 1)

    def handle_transfer_source_change(self):
        self.populate_transfer_destinations()

    def populate_transfer_destinations(self):
        self.t_to.blockSignals(True)
        self.t_to.clear()
        
        source_data = self.t_from.currentData()
        if not source_data:
            self.t_to.blockSignals(False)
            return

        if source_data[0] != 'cash':
            self.t_to.addItem("Cash Ledger", ('cash', None))
            
        if hasattr(self, 'banks_list'):
            for b_name, b_id in self.banks_list:
                if source_data[0] == 'bank' and source_data[1] == b_id:
                    continue
                self.t_to.addItem(b_name, ('bank', b_id))
            
        self.t_to.blockSignals(False)

    def save_fund_transfer(self):
        from_data = self.t_from.currentData()
        to_data = self.t_to.currentData()
        amount = self.t_amount.value()
        remarks = self.t_remarks.text().strip() or None
        date_q = self.t_date.date()
        tx_date = datetime.date(date_q.year(), date_q.month(), date_q.day())

        if not from_data or not to_data:
            QMessageBox.warning(self, "Validation Error", "Please select valid Source and Destination accounts.")
            return
        if from_data == to_data:
            QMessageBox.warning(self, "Validation Error", "Source and Destination accounts cannot be the same.")
            return

        from database import validate_period_open, record_audit_log
        ok_p, msg_p = validate_period_open(tx_date)
        if not ok_p:
            QMessageBox.warning(self, "Period Locked", msg_p)
            return

        if amount <= 0:
            QMessageBox.warning(self, "Validation Error", "Transfer amount must be greater than zero.")
            return

        session = Session()
        try:
            from_name = ""
            to_name = ""
            
            if from_data[0] == 'bank':
                bank_from = session.query(BankAccount).get(from_data[1])
                if not bank_from:
                    QMessageBox.warning(self, "Error", "Source bank account not found.")
                    session.close()
                    return
                from_name = f"{bank_from.bank_name} ({bank_from.account_name})"
                if bank_from.balance < amount:
                    QMessageBox.warning(self, "Insufficient Funds", f"Insufficient balance in {from_name}.\nAvailable: ₹{format_inr(bank_from.balance)}")
                    session.close()
                    return
            else:
                from_name = "Cash Ledger"
                cash_in = session.query(func.sum(CashTransaction.amount)).filter(CashTransaction.transaction_type == 'in').scalar() or 0.0
                cash_out = session.query(func.sum(CashTransaction.amount)).filter(CashTransaction.transaction_type == 'out').scalar() or 0.0
                cash_balance = cash_in - cash_out
                if cash_balance < amount:
                    QMessageBox.warning(self, "Insufficient Funds", f"Insufficient cash in hand.\nAvailable: ₹{format_inr(cash_balance)}")
                    session.close()
                    return

            if to_data[0] == 'bank':
                bank_to = session.query(BankAccount).get(to_data[1])
                if not bank_to:
                    QMessageBox.warning(self, "Error", "Destination bank account not found.")
                    session.close()
                    return
                to_name = f"{bank_to.bank_name} ({bank_to.account_name})"
            else:
                to_name = "Cash Ledger"

            transfer = FundTransfer(
                date=tx_date,
                from_type=from_data[0],
                from_account_id=from_data[1] if from_data[0] == 'bank' else None,
                to_type=to_data[0],
                to_account_id=to_data[1] if to_data[0] == 'bank' else None,
                amount=amount,
                remarks=remarks
            )
            session.add(transfer)
            session.flush()

            desc_out = f"Fund Transfer to {to_name}. Remarks: {remarks or '-'}"
            desc_in = f"Fund Transfer from {from_name}. Remarks: {remarks or '-'}"

            if from_data[0] == 'bank':
                tx_out = BankTransaction(
                    date=tx_date, transaction_type='withdrawal', account_id=from_data[1],
                    amount=amount, source_type='transfer', source_id=transfer.id, description=desc_out
                )
                session.add(tx_out)
                bank_from.balance -= amount
            else:
                tx_out = CashTransaction(
                    date=tx_date, transaction_type='out', amount=amount,
                    source_type='transfer', source_id=transfer.id, description=desc_out
                )
                session.add(tx_out)

            if to_data[0] == 'bank':
                tx_in = BankTransaction(
                    date=tx_date, transaction_type='deposit', account_id=to_data[1],
                    amount=amount, source_type='transfer', source_id=transfer.id, description=desc_in
                )
                session.add(tx_in)
                bank_to.balance += amount
            else:
                tx_in = CashTransaction(
                    date=tx_date, transaction_type='in', amount=amount,
                    source_type='transfer', source_id=transfer.id, description=desc_in
                )
                session.add(tx_in)

            from utils.accounting import post_fund_transfer_voucher
            post_fund_transfer_voucher(session, transfer)
            record_audit_log(session, "FUND_TRANSFER", "FundTransfer", entity_id=transfer.id, summary=f"Transfer ₹{amount:.2f}: {from_name} -> {to_name}")

            session.commit()
            QMessageBox.information(self, "Success", f"Successfully transferred ₹{format_inr(amount)} from {from_name} to {to_name}.")
            self.t_amount.setValue(0.0)
            self.t_remarks.clear()
            self.refresh_data()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to execute transfer: {e}")
        finally:
            session.close()

    def delete_fund_transfer_record(self, transfer_id):
        confirm = QMessageBox.question(
            self, "Confirm Delete",
            "Are you sure you want to delete/revert this transfer record?\nThe source and destination balances will be reverted.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return

        session = Session()
        try:
            transfer = session.query(FundTransfer).get(transfer_id)
            if not transfer:
                QMessageBox.warning(self, "Error", "Transfer record not found.")
                session.close()
                return

            from database import validate_period_open, record_audit_log
            from utils.accounting import delete_journal_voucher
            ok_p, msg_p = validate_period_open(transfer.date, session=session)
            if not ok_p:
                QMessageBox.warning(self, "Period Locked", msg_p)
                session.close()
                return

            if transfer.to_type == 'bank':
                bank_to = session.query(BankAccount).get(transfer.to_account_id)
                if bank_to:
                    if bank_to.balance < transfer.amount:
                        QMessageBox.warning(self, "Validation Error", f"Cannot delete transfer. Destination bank account {bank_to.bank_name} has insufficient funds to revert this transfer.")
                        session.close()
                        return
                    bank_to.balance -= transfer.amount
            else:
                cash_in = session.query(func.sum(CashTransaction.amount)).filter(CashTransaction.transaction_type == 'in').scalar() or 0.0
                cash_out = session.query(func.sum(CashTransaction.amount)).filter(CashTransaction.transaction_type == 'out').scalar() or 0.0
                cash_balance = cash_in - cash_out
                if cash_balance < transfer.amount:
                    QMessageBox.warning(self, "Validation Error", f"Cannot delete transfer. Cash Ledger has insufficient funds to revert this transfer.")
                    session.close()
                    return

            if transfer.from_type == 'bank':
                bank_from = session.query(BankAccount).get(transfer.from_account_id)
                if bank_from:
                    bank_from.balance += transfer.amount

            session.query(CashTransaction).filter_by(source_type='transfer', source_id=transfer.id).delete()
            session.query(BankTransaction).filter_by(source_type='transfer', source_id=transfer.id).delete()
            t_id = transfer.id
            delete_journal_voucher(session, "fund_transfer", t_id)
            session.delete(transfer)
            record_audit_log(session, "DELETE_FUND_TRANSFER", "FundTransfer", entity_id=t_id, summary=f"Reverted transfer ₹{transfer.amount:.2f}")
            session.commit()
            
            QMessageBox.information(self, "Success", "Transfer reverted and deleted successfully.")
            self.refresh_data()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to revert transfer: {e}")
        finally:
            session.close()

    def setup_direct_tab(self):
        # Vertical stacked layout: Top = New Direct Inflow / Outflow, Bottom = Direct Transactions Log
        layout = QVBoxLayout(self.direct_tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Top Block: Form Card
        form_frame = QFrame()
        form_frame.setProperty("class", "CardFrame")
        form_layout = QVBoxLayout(form_frame)
        form_layout.setContentsMargins(16, 12, 16, 14)
        form_layout.setSpacing(10)

        # Header Row
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("New Direct Inflow / Outflow")
        lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #0f172a;")
        header_row.addWidget(lbl)
        header_row.addStretch()
        form_layout.addLayout(header_row)

        self.d_date = QDateEdit()
        self.d_date.setCalendarPopup(True)
        self.d_date.setDate(QDate.currentDate())

        self.d_type = QComboBox()
        self.d_type.addItems(["Deposit (Inflow)", "Withdrawal (Outflow)"])

        self.d_account_type = QComboBox()
        self.d_account_type.addItems(["Cash Ledger", "Bank Account"])
        self.d_account_type.currentIndexChanged.connect(self.handle_direct_account_type_change)

        self.d_bank = QComboBox()
        self.d_bank.setEnabled(False)

        self.d_amount = QDoubleSpinBox()
        self.d_amount.setRange(0.0, 9999999.0)
        self.d_amount.setValue(0.0)
        self.d_amount.setDecimals(2)

        self.d_desc = QLineEdit()
        self.d_desc.setPlaceholderText("Description (e.g. Capital, rent, interest)")

        self.d_save_btn = QPushButton("Save Transaction")
        self.d_save_btn.setProperty("class", "btn-success")
        self.d_save_btn.setFixedHeight(34)
        self.d_save_btn.setCursor(Qt.PointingHandCursor)
        self.d_save_btn.clicked.connect(self.save_direct_transaction)

        # Grid layout for inputs (4 Columns x 2 Rows)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)

        def make_field(label_text, widget):
            w = QWidget()
            vl = QVBoxLayout(w)
            vl.setContentsMargins(0, 0, 0, 0)
            vl.setSpacing(4)
            lbl_f = QLabel(label_text)
            lbl_f.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #475569;")
            vl.addWidget(lbl_f)
            vl.addWidget(widget)
            return w

        f_date = make_field("Transaction Date", self.d_date)
        f_type = make_field("Transaction Type *", self.d_type)
        f_acc = make_field("Account Type *", self.d_account_type)
        f_bank = make_field("Select Bank", self.d_bank)

        f_amt = make_field("Amount (₹) *", self.d_amount)
        f_desc = make_field("Description *", self.d_desc)

        btn_w = QWidget()
        btn_w_l = QVBoxLayout(btn_w)
        btn_w_l.setContentsMargins(0, 0, 0, 0)
        btn_w_l.setSpacing(4)
        lbl_spacer = QLabel(" ")
        lbl_spacer.setStyleSheet("font-size: 11.5px;")
        btn_w_l.addWidget(lbl_spacer)
        btn_w_l.addWidget(self.d_save_btn)

        grid.addWidget(f_date, 0, 0)
        grid.addWidget(f_type, 0, 1)
        grid.addWidget(f_acc, 0, 2)
        grid.addWidget(f_bank, 0, 3)

        grid.addWidget(f_amt, 1, 0)
        grid.addWidget(f_desc, 1, 1, 1, 2)
        grid.addWidget(btn_w, 1, 3)

        form_layout.addLayout(grid)
        layout.addWidget(form_frame)

        # Bottom Card: Direct Transactions History Table
        history_frame = QFrame()
        history_frame.setProperty("class", "CardFrame")
        history_layout = QVBoxLayout(history_frame)
        history_layout.setContentsMargins(16, 12, 16, 14)
        history_layout.setSpacing(10)
        
        history_title = QLabel("Direct Transactions Log")
        history_title.setStyleSheet("font-size: 15px; font-weight: bold; color: #0f172a;")
        history_layout.addWidget(history_title)

        self.direct_table = QTableWidget()
        self.direct_table.setColumnCount(7)
        self.direct_table.setHorizontalHeaderLabels([
            "ID", "Date", "Type", "Account", "Amount (₹)", "Description", "Actions"
        ])
        self.direct_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.direct_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.direct_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Fixed)
        self.direct_table.setColumnWidth(6, 120)
        self.direct_table.verticalHeader().setVisible(False)
        self.direct_table.verticalHeader().setDefaultSectionSize(48)
        history_layout.addWidget(self.direct_table)

        # Lazy loading state
        self.direct_offset = 0
        self.has_more_direct = True
        self.direct_table.verticalScrollBar().valueChanged.connect(self.handle_direct_scroll)

        layout.addWidget(history_frame, 1)

    def handle_direct_account_type_change(self, index):
        self.d_bank.setEnabled(index == 1)

    def save_direct_transaction(self):
        tx_type = "deposit" if "Deposit" in self.d_type.currentText() else "withdrawal"
        account_type = "cash" if "Cash" in self.d_account_type.currentText() else "bank"
        bank_id = self.d_bank.currentData() if account_type == "bank" else None
        amount = self.d_amount.value()
        desc = self.d_desc.text().strip()
        date_q = self.d_date.date()
        tx_date = datetime.date(date_q.year(), date_q.month(), date_q.day())

        if account_type == "bank" and not bank_id:
            QMessageBox.warning(self, "Validation Error", "Please select a valid Bank Account.")
            return

        if amount <= 0:
            QMessageBox.warning(self, "Validation Error", "Amount must be greater than zero.")
            return

        if not desc:
            QMessageBox.warning(self, "Validation Error", "Please enter a description.")
            return

        from database import validate_period_open, record_audit_log
        ok_p, msg_p = validate_period_open(tx_date)
        if not ok_p:
            QMessageBox.warning(self, "Period Locked", msg_p)
            return

        session = Session()
        try:
            target_name = ""
            if account_type == "bank":
                bank = session.query(BankAccount).get(bank_id)
                if not bank:
                    QMessageBox.warning(self, "Error", "Bank account not found.")
                    session.close()
                    return
                target_name = f"{bank.bank_name} ({bank.account_name})"
                
                if tx_type == "withdrawal" and bank.balance < amount:
                    QMessageBox.warning(self, "Insufficient Funds", f"Insufficient funds in bank account.\nAvailable: ₹{format_inr(bank.balance)}")
                    session.close()
                    return
            else:
                target_name = "Cash Ledger"
                if tx_type == "withdrawal":
                    cash_in = session.query(func.sum(CashTransaction.amount)).filter(CashTransaction.transaction_type == 'in').scalar() or 0.0
                    cash_out = session.query(func.sum(CashTransaction.amount)).filter(CashTransaction.transaction_type == 'out').scalar() or 0.0
                    cash_balance = cash_in - cash_out
                    if cash_balance < amount:
                        QMessageBox.warning(self, "Insufficient Funds", f"Insufficient cash in hand.\nAvailable: ₹{format_inr(cash_balance)}")
                        session.close()
                        return

            dt = DirectTransaction(
                date=tx_date,
                transaction_type=tx_type,
                account_type=account_type,
                bank_id=bank_id,
                amount=amount,
                description=desc
            )
            session.add(dt)
            session.flush()

            if account_type == "bank":
                db_tx_type = "deposit" if tx_type == "deposit" else "withdrawal"
                tx = BankTransaction(
                    date=tx_date,
                    transaction_type=db_tx_type,
                    account_id=bank_id,
                    amount=amount,
                    source_type='direct',
                    source_id=dt.id,
                    description=f"Direct {tx_type.capitalize()}: {desc}"
                )
                session.add(tx)
                
                if tx_type == "deposit":
                    bank.balance += amount
                else:
                    bank.balance -= amount
            else:
                db_tx_type = "in" if tx_type == "deposit" else "out"
                tx = CashTransaction(
                    date=tx_date,
                    transaction_type=db_tx_type,
                    amount=amount,
                    source_type='direct',
                    source_id=dt.id,
                    description=f"Direct {tx_type.capitalize()}: {desc}"
                )
                session.add(tx)

            from utils.accounting import post_direct_transaction_voucher
            post_direct_transaction_voucher(session, dt)
            record_audit_log(session, "DIRECT_TRANSACTION", "DirectTransaction", entity_id=dt.id, summary=f"Direct {tx_type}: ₹{amount:.2f} ({desc})")

            session.commit()
            QMessageBox.information(self, "Success", f"Direct {tx_type.capitalize()} of ₹{format_inr(amount)} recorded in {target_name} successfully.")
            self.d_amount.setValue(0.0)
            self.d_desc.clear()
            self.refresh_data()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to save direct transaction: {e}")
        finally:
            session.close()

    def delete_direct_transaction_record(self, transaction_id):
        confirm = QMessageBox.question(
            self, "Confirm Delete",
            "Are you sure you want to delete/revert this direct transaction?\nThe balances will be reverted.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return

        session = Session()
        try:
            dt = session.query(DirectTransaction).get(transaction_id)
            if not dt:
                QMessageBox.warning(self, "Error", "Transaction record not found.")
                session.close()
                return

            from database import validate_period_open, record_audit_log
            from utils.accounting import delete_journal_voucher
            ok_p, msg_p = validate_period_open(dt.date, session=session)
            if not ok_p:
                QMessageBox.warning(self, "Period Locked", msg_p)
                session.close()
                return

            if dt.transaction_type == 'deposit':
                if dt.account_type == 'bank':
                    bank = session.query(BankAccount).get(dt.bank_id)
                    if bank and bank.balance < dt.amount:
                        QMessageBox.warning(self, "Validation Error", f"Cannot delete transaction. Bank account {bank.bank_name} has insufficient balance to revert this deposit.")
                        session.close()
                        return
                    if bank:
                        bank.balance -= dt.amount
                else:
                    cash_in = session.query(func.sum(CashTransaction.amount)).filter(CashTransaction.transaction_type == 'in').scalar() or 0.0
                    cash_out = session.query(func.sum(CashTransaction.amount)).filter(CashTransaction.transaction_type == 'out').scalar() or 0.0
                    cash_balance = cash_in - cash_out
                    if cash_balance < dt.amount:
                        QMessageBox.warning(self, "Validation Error", f"Cannot delete transaction. Cash Ledger has insufficient balance to revert this deposit.")
                        session.close()
                        return
            else:
                if dt.account_type == 'bank':
                    bank = session.query(BankAccount).get(dt.bank_id)
                    if bank:
                        bank.balance += dt.amount

            cash_txs = session.query(CashTransaction).filter_by(source_type='direct', source_id=dt.id).all()
            for tx in cash_txs:
                session.delete(tx)

            bank_txs = session.query(BankTransaction).filter_by(source_type='direct', source_id=dt.id).all()
            for tx in bank_txs:
                session.delete(tx)

            dt_id = dt.id
            delete_journal_voucher(session, "direct_tx", dt_id)
            session.delete(dt)
            record_audit_log(session, "DELETE_DIRECT_TX", "DirectTransaction", entity_id=dt_id, summary=f"Deleted Direct Transaction ₹{dt.amount:.2f}")
            session.commit()
            
            QMessageBox.information(self, "Success", "Direct transaction deleted and balances reverted successfully.")
            self.refresh_data()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to revert direct transaction: {e}")
        finally:
            session.close()

    def refresh_data(self):
        session = Session()
        try:
            # 1. Load Customers
            curr_cust_id = self.c_customer_combo.currentData()
            self.c_customer_combo.blockSignals(True)
            self.c_customer_combo.clear()
            self.c_customer_combo.addItem("-- Select Customer --", None)
            self.customers_cache = {}
            customers = session.query(Customer).all()
            for c in customers:
                self.customers_cache[c.id] = c
                self.c_customer_combo.addItem(c.name, c.id)
            self.c_customer_combo.update_completer()
            if curr_cust_id:
                for idx in range(self.c_customer_combo.count()):
                    if self.c_customer_combo.itemData(idx) == curr_cust_id:
                        self.c_customer_combo.setCurrentIndex(idx)
                        break
            self.c_customer_combo.blockSignals(False)
            self.update_cust_outstanding_lbl()
            self.check_c_customer_match()

            # 2. Load Suppliers
            curr_supp_id = self.s_supplier_combo.currentData()
            self.s_supplier_combo.blockSignals(True)
            self.s_supplier_combo.clear()
            self.s_supplier_combo.addItem("-- Select Supplier --", None)
            self.suppliers_cache = {}
            suppliers = session.query(Supplier).all()
            for s in suppliers:
                self.suppliers_cache[s.id] = s
                self.s_supplier_combo.addItem(s.name, s.id)
            self.s_supplier_combo.update_completer()
            if curr_supp_id:
                for idx in range(self.s_supplier_combo.count()):
                    if self.s_supplier_combo.itemData(idx) == curr_supp_id:
                        self.s_supplier_combo.setCurrentIndex(idx)
                        break
            self.s_supplier_combo.blockSignals(False)
            self.update_supp_outstanding_lbl()
            self.check_s_supplier_match()

            # 3. Load Banks
            self.c_bank.clear()
            self.s_bank.clear()
            self.banks_list = []
            banks = session.query(BankAccount).all()
            for b in banks:
                self.c_bank.addItem(f"{b.bank_name} ({b.account_name})", b.id)
                self.s_bank.addItem(f"{b.bank_name} ({b.account_name})", b.id)
                self.banks_list.append((f"{b.bank_name} ({b.account_name})", b.id))

            # Populate transfer "From" dropdown
            self.t_from.blockSignals(True)
            current_from_data = self.t_from.currentData()
            self.t_from.clear()
            self.t_from.addItem("Cash Ledger", ('cash', None))
            for b_name, b_id in self.banks_list:
                self.t_from.addItem(b_name, ('bank', b_id))
            
            if current_from_data:
                for idx in range(self.t_from.count()):
                    if self.t_from.itemData(idx) == current_from_data:
                        self.t_from.setCurrentIndex(idx)
                        break
            self.t_from.blockSignals(False)
            
            self.populate_transfer_destinations()

            # Populate direct "Bank" dropdown
            self.d_bank.blockSignals(True)
            current_bank_id = self.d_bank.currentData()
            self.d_bank.clear()
            for b_name, b_id in self.banks_list:
                self.d_bank.addItem(b_name, b_id)
            if current_bank_id:
                for idx in range(self.d_bank.count()):
                    if self.d_bank.itemData(idx) == current_bank_id:
                        self.d_bank.setCurrentIndex(idx)
                        break
            self.d_bank.blockSignals(False)

            # 4. Load histories
            self.load_payments_history(reset=True)
            self.load_transfers_history(reset=True)
            self.load_direct_history(reset=True)

        except Exception as e:
            print(f"Error loading payments view data: {e}")
        finally:
            session.close()

    def handle_history_scroll(self, value):
        scrollbar = self.history_table.verticalScrollBar()
        if value == scrollbar.maximum() and scrollbar.maximum() > 0:
            if self.has_more_history:
                self.history_offset += 25
                self.load_payments_history(reset=False)

    def handle_transfer_scroll(self, value):
        scrollbar = self.transfer_table.verticalScrollBar()
        if value == scrollbar.maximum() and scrollbar.maximum() > 0:
            if self.has_more_transfers:
                self.transfer_offset += 25
                self.load_transfers_history(reset=False)

    def handle_direct_scroll(self, value):
        scrollbar = self.direct_table.verticalScrollBar()
        if value == scrollbar.maximum() and scrollbar.maximum() > 0:
            if self.has_more_direct:
                self.direct_offset += 25
                self.load_direct_history(reset=False)

    def load_payments_history(self, reset=True):
        if not isinstance(reset, bool):
            reset = True

        if reset:
            self.history_offset = 0
            self.has_more_history = True
            self.history_table.setRowCount(0)

        session = Session()
        try:
            history = session.query(Payment).order_by(Payment.id.desc()).offset(self.history_offset).limit(25).all()
            if len(history) < 25:
                self.has_more_history = False

            start_row = self.history_table.rowCount()
            self.history_table.setRowCount(start_row + len(history))
            for offset_idx, p in enumerate(history):
                i = start_row + offset_idx
                self.history_table.setItem(i, 0, QTableWidgetItem(str(p.id)))
                self.history_table.setItem(i, 1, QTableWidgetItem(p.date.strftime("%Y-%m-%d")))
                self.history_table.setItem(i, 2, QTableWidgetItem(p.party_type.capitalize()))
                
                # Fetch party name
                name = "-"
                if p.party_type == 'customer':
                    c_obj = session.query(Customer).get(p.party_id)
                    if c_obj: name = c_obj.name
                else:
                    s_obj = session.query(Supplier).get(p.party_id)
                    if s_obj: name = s_obj.name
                self.history_table.setItem(i, 3, QTableWidgetItem(name))

                val_item = QTableWidgetItem(f"₹{format_inr(p.amount)}")
                if p.party_type == 'customer':
                    val_item.setForeground(Qt.green)
                else:
                    val_item.setForeground(Qt.red)
                self.history_table.setItem(i, 4, val_item)
                
                self.history_table.setItem(i, 5, QTableWidgetItem(p.payment_mode))
                
                remarks_text = p.remarks or ""
                if p.party_type == 'supplier' and p.purchase_id:
                    from models import PurchaseMaster
                    pur = session.query(PurchaseMaster).get(p.purchase_id)
                    if pur:
                        invoice_suffix = f" [Against Bill: {pur.invoice_number}]"
                        if remarks_text:
                            remarks_text = f"{remarks_text} {invoice_suffix}"
                        else:
                            remarks_text = invoice_suffix.strip()
                elif p.party_type == 'customer' and p.sales_id:
                    from models import SalesMaster
                    sal = session.query(SalesMaster).get(p.sales_id)
                    if sal:
                        invoice_suffix = f" [Against Invoice: {sal.invoice_number}]"
                        if remarks_text:
                            remarks_text = f"{remarks_text} {invoice_suffix}"
                        else:
                            remarks_text = invoice_suffix.strip()
                elif p.party_type == 'customer' and getattr(p, 'job_id', None):
                    from models import ServiceJob
                    job = session.query(ServiceJob).get(p.job_id)
                    if job:
                        invoice_suffix = f" [Against Job Card: {job.job_number}]"
                        if remarks_text:
                            remarks_text = f"{remarks_text} {invoice_suffix}"
                        else:
                            remarks_text = invoice_suffix.strip()
                self.history_table.setItem(i, 6, QTableWidgetItem(remarks_text))
                
                # Action Buttons
                actions_widget = QWidget()
                actions_layout = QHBoxLayout(actions_widget)
                actions_layout.setContentsMargins(4, 2, 4, 2)
                actions_layout.setSpacing(6)
                actions_layout.setAlignment(Qt.AlignCenter)
                
                view_btn = QPushButton("View")
                view_btn.setProperty("class", "btn-action-view")
                view_btn.setCursor(Qt.PointingHandCursor)
                view_btn.clicked.connect(lambda checked, pid=p.id: self.view_payment_details(pid))
                actions_layout.addWidget(view_btn)
                
                del_btn = QPushButton("Delete")
                del_btn.setProperty("class", "btn-action-delete")
                del_btn.setCursor(Qt.PointingHandCursor)
                del_btn.clicked.connect(lambda checked, pid=p.id: self.delete_payment_record(pid))
                actions_layout.addWidget(del_btn)
                
                self.history_table.setCellWidget(i, 7, actions_widget)
        except Exception as e:
            print(f"Error loading payments history: {e}")
        finally:
            session.close()

    def load_transfers_history(self, reset=True):
        if not isinstance(reset, bool):
            reset = True

        if reset:
            self.transfer_offset = 0
            self.has_more_transfers = True
            self.transfer_table.setRowCount(0)

        session = Session()
        try:
            transfers = session.query(FundTransfer).order_by(FundTransfer.id.desc()).offset(self.transfer_offset).limit(25).all()
            if len(transfers) < 25:
                self.has_more_transfers = False

            start_row = self.transfer_table.rowCount()
            self.transfer_table.setRowCount(start_row + len(transfers))
            for offset_idx, t in enumerate(transfers):
                i = start_row + offset_idx
                self.transfer_table.setItem(i, 0, QTableWidgetItem(str(t.id)))
                self.transfer_table.setItem(i, 1, QTableWidgetItem(t.date.strftime("%Y-%m-%d")))
                
                if t.from_type == 'bank':
                    from_lbl = f"{t.from_account.bank_name if t.from_account else 'Unknown Bank'}"
                else:
                    from_lbl = "Cash Ledger"
                self.transfer_table.setItem(i, 2, QTableWidgetItem(from_lbl))
                
                if t.to_type == 'bank':
                    to_lbl = f"{t.to_account.bank_name if t.to_account else 'Unknown Bank'}"
                else:
                    to_lbl = "Cash Ledger"
                self.transfer_table.setItem(i, 3, QTableWidgetItem(to_lbl))
                
                self.transfer_table.setItem(i, 4, QTableWidgetItem(f"₹{format_inr(t.amount)}"))
                
                actions_widget = QWidget()
                actions_layout = QHBoxLayout(actions_widget)
                actions_layout.setContentsMargins(4, 2, 4, 2)
                actions_layout.setSpacing(6)
                actions_layout.setAlignment(Qt.AlignCenter)
                
                del_btn = QPushButton("Delete")
                del_btn.setProperty("class", "btn-action-delete")
                del_btn.setCursor(Qt.PointingHandCursor)
                del_btn.clicked.connect(lambda checked, tid=t.id: self.delete_fund_transfer_record(tid))
                actions_layout.addWidget(del_btn)
                
                self.transfer_table.setCellWidget(i, 5, actions_widget)
        except Exception as e:
            print(f"Error loading transfers history: {e}")
        finally:
            session.close()

    def load_direct_history(self, reset=True):
        if not isinstance(reset, bool):
            reset = True

        if reset:
            self.direct_offset = 0
            self.has_more_direct = True
            self.direct_table.setRowCount(0)

        session = Session()
        try:
            direct_txs = session.query(DirectTransaction).order_by(DirectTransaction.id.desc()).offset(self.direct_offset).limit(25).all()
            if len(direct_txs) < 25:
                self.has_more_direct = False

            start_row = self.direct_table.rowCount()
            self.direct_table.setRowCount(start_row + len(direct_txs))
            for offset_idx, t in enumerate(direct_txs):
                i = start_row + offset_idx
                self.direct_table.setItem(i, 0, QTableWidgetItem(str(t.id)))
                self.direct_table.setItem(i, 1, QTableWidgetItem(t.date.strftime("%Y-%m-%d")))
                
                type_item = QTableWidgetItem(t.transaction_type.capitalize())
                if t.transaction_type == 'deposit':
                    type_item.setForeground(Qt.green)
                else:
                    type_item.setForeground(Qt.red)
                self.direct_table.setItem(i, 2, type_item)
                
                if t.account_type == 'bank':
                    acc_lbl = f"Bank: {t.bank_account.bank_name if t.bank_account else 'Unknown Bank'}"
                else:
                    acc_lbl = "Cash Ledger"
                self.direct_table.setItem(i, 3, QTableWidgetItem(acc_lbl))
                
                self.direct_table.setItem(i, 4, QTableWidgetItem(f"₹{format_inr(t.amount)}"))
                self.direct_table.setItem(i, 5, QTableWidgetItem(t.description or ""))
                
                actions_widget = QWidget()
                actions_layout = QHBoxLayout(actions_widget)
                actions_layout.setContentsMargins(4, 2, 4, 2)
                actions_layout.setSpacing(6)
                actions_layout.setAlignment(Qt.AlignCenter)
                
                del_btn = QPushButton("Delete")
                del_btn.setProperty("class", "btn-action-delete")
                del_btn.setCursor(Qt.PointingHandCursor)
                del_btn.clicked.connect(lambda checked, tid=t.id: self.delete_direct_transaction_record(tid))
                actions_layout.addWidget(del_btn)
                
                self.direct_table.setCellWidget(i, 6, actions_widget)
        except Exception as e:
            print(f"Error loading direct history: {e}")
        finally:
            session.close()

    def check_c_customer_match(self):
        text = self.c_customer_combo.currentText().strip()
        if not text or text == "-- Select Customer --":
            self.add_c_cust_btn.hide()
            return
        
        matched = False
        for i in range(self.c_customer_combo.count()):
            item_text = self.c_customer_combo.itemText(i).strip()
            if item_text and item_text != "-- Select Customer --" and item_text.lower() == text.lower():
                matched = True
                if self.c_customer_combo.currentIndex() != i:
                    self.c_customer_combo.blockSignals(True)
                    self.c_customer_combo.setCurrentIndex(i)
                    self.c_customer_combo.blockSignals(False)
                    self.update_cust_outstanding_lbl()
                break
        
        if not matched:
            self.add_c_cust_btn.show()
        else:
            self.add_c_cust_btn.hide()

    def handle_add_c_customer_click(self):
        from ui.masters.customers import CustomerDialog
        typed_text = self.c_customer_combo.currentText().strip()
        if typed_text == "-- Select Customer --":
            typed_text = ""
        dlg = CustomerDialog(initial_name=typed_text, parent=self)
        if dlg.exec() == QDialog.Accepted and hasattr(dlg, 'saved_customer_id'):
            self.refresh_data()
            for idx in range(self.c_customer_combo.count()):
                if self.c_customer_combo.itemData(idx) == dlg.saved_customer_id:
                    self.c_customer_combo.setCurrentIndex(idx)
                    break

    def update_cust_outstanding_lbl(self):
        cust_id = self.c_customer_combo.currentData()
        if cust_id and hasattr(self, 'customers_cache') and cust_id in self.customers_cache:
            session = Session()
            try:
                latest_cust = session.query(Customer).get(cust_id)
                if latest_cust:
                    self.c_outstanding_lbl.setText(f"Current Outstanding: ₹{format_inr(latest_cust.outstanding_balance)}")
            finally:
                session.close()
            self.populate_cust_sales()
            selection = self.c_sales_combo.currentData()
            if selection:
                self.load_customer_bill_page(selection)
            else:
                self.load_customer_ledger_page(cust_id)
        else:
            self.c_outstanding_lbl.setText("Current Outstanding: ₹0.00")
            self.populate_cust_sales()
            if hasattr(self, 'cust_helper_stack'):
                self.cust_helper_stack.setCurrentIndex(0)

    def populate_cust_sales(self):
        cust_id = self.c_customer_combo.currentData()
        self.c_sales_combo.blockSignals(True)
        self.c_sales_combo.clear()
        self.c_sales_combo.addItem("-- Receive Against General Outstanding --", None)
        if cust_id:
            session = Session()
            try:
                from models import SalesMaster, ServiceJob
                cust = session.query(Customer).get(cust_id)
                invoices = session.query(SalesMaster).filter(
                    SalesMaster.customer_id == cust_id,
                    SalesMaster.balance_receivable > 0
                ).order_by(SalesMaster.date.desc()).all()
                for inv in invoices:
                    self.c_sales_combo.addItem(f"Sales: {inv.invoice_number} (Bal: ₹{format_inr(inv.balance_receivable)})", {"type": "sale", "id": inv.id})

                if cust and cust.mobile:
                    jobs = session.query(ServiceJob).filter(
                        ServiceJob.mobile == cust.mobile,
                        ServiceJob.balance > 0
                    ).order_by(ServiceJob.created_at.desc()).all()
                    for j in jobs:
                        self.c_sales_combo.addItem(f"Repair Job: {j.job_number} - {j.device_model} (Bal: ₹{format_inr(j.balance)})", {"type": "job", "id": j.id})
            except Exception as e:
                print(f"Error loading customer invoices and jobs: {e}")
            finally:
                session.close()
        self.c_sales_combo.blockSignals(False)

    def handle_cust_sales_selection(self):
        selection = self.c_sales_combo.currentData()
        if selection and isinstance(selection, dict):
            session = Session()
            try:
                if selection.get("type") == "sale":
                    from models import SalesMaster
                    s = session.query(SalesMaster).get(selection["id"])
                    if s:
                        self.c_amount.setValue(s.balance_receivable)
                elif selection.get("type") == "job":
                    from models import ServiceJob
                    j = session.query(ServiceJob).get(selection["id"])
                    if j:
                        self.c_amount.setValue(j.balance)
            except Exception as e:
                print(f"Error reading bill details: {e}")
            finally:
                session.close()
            self.load_customer_bill_page(selection)
        elif selection:
            session = Session()
            try:
                from models import SalesMaster
                s = session.query(SalesMaster).get(selection)
                if s:
                    self.c_amount.setValue(s.balance_receivable)
            except Exception as e:
                print(f"Error reading sales invoice details: {e}")
            finally:
                session.close()
            self.load_customer_bill_page({"type": "sale", "id": selection})
        else:
            self.c_amount.setValue(0.0)
            cust_id = self.c_customer_combo.currentData()
            if cust_id:
                self.load_customer_ledger_page(cust_id)
            elif hasattr(self, 'cust_helper_stack'):
                self.cust_helper_stack.setCurrentIndex(0)

    def handle_cust_pending_table_double_click(self, row, col):
        item = self.cust_pending_table.item(row, 0)
        if item:
            data = item.data(Qt.UserRole)
            if isinstance(data, dict):
                self.select_cust_sale_or_job(data.get("type"), data.get("id"))

    def select_cust_sale_or_job(self, ref_type, ref_id):
        for idx in range(self.c_sales_combo.count()):
            data = self.c_sales_combo.itemData(idx)
            if isinstance(data, dict) and data.get("type") == ref_type and data.get("id") == ref_id:
                self.c_sales_combo.setCurrentIndex(idx)
                break

    def update_cust_live_calc(self):
        selection = self.c_sales_combo.currentData()
        if not selection or not isinstance(selection, dict):
            if hasattr(self, 'cust_live_calc_lbl'):
                self.cust_live_calc_lbl.setText("Enter amount above to preview settlement.")
            return

        session = Session()
        try:
            from models import SalesMaster, ServiceJob
            bal = 0.0
            if selection.get("type") == "sale":
                s = session.query(SalesMaster).get(selection["id"])
                if s:
                    bal = s.balance_receivable
            elif selection.get("type") == "job":
                j = session.query(ServiceJob).get(selection["id"])
                if j:
                    bal = j.balance

            amt = self.c_amount.value()
            if hasattr(self, 'cust_live_calc_lbl'):
                if amt <= 0:
                    self.cust_live_calc_lbl.setText(f"Outstanding on this bill: ₹{format_inr(bal)}. Enter amount above to preview settlement.")
                elif amt >= bal - 0.001:
                    self.cust_live_calc_lbl.setText(f"🎉 Collecting ₹{format_inr(amt)} will FULLY SETTLE this invoice/job! Remaining Balance: ₹0.00")
                else:
                    rem = bal - amt
                    self.cust_live_calc_lbl.setText(f"⚡ Collecting ₹{format_inr(amt)} will reduce balance from ₹{format_inr(bal)} to ₹{format_inr(rem)}.")
        except Exception as e:
            print(f"Error updating customer live preview: {e}")
        finally:
            session.close()

    def load_customer_ledger_page(self, cust_id):
        session = Session()
        try:
            from models import SalesMaster, ServiceJob
            cust = session.query(Customer).get(cust_id)
            if not cust:
                return

            self.cust_pending_title.setText(f"Pending Receivables — {cust.name}")

            # 1. Fetch pending sales
            sales = session.query(SalesMaster).filter(
                SalesMaster.customer_id == cust_id,
                SalesMaster.balance_receivable > 0
            ).order_by(SalesMaster.date.desc(), SalesMaster.id.desc()).all()

            # 2. Fetch pending repair jobs
            jobs = []
            if cust.mobile:
                jobs = session.query(ServiceJob).filter(
                    ServiceJob.mobile == cust.mobile,
                    ServiceJob.balance > 0
                ).order_by(ServiceJob.created_at.desc(), ServiceJob.id.desc()).all()

            total_items = len(sales) + len(jobs)
            total_due = sum(s.balance_receivable for s in sales) + sum(j.balance for j in jobs)

            self.cust_pending_count_chip.setText(f"{total_items} Open Receivables")
            self.cust_pending_total_chip.setText(f"Total Due: ₹{format_inr(total_due)}")

            # Populate pending table
            self.cust_pending_table.setRowCount(total_items)
            if total_items == 0:
                self.cust_pending_table.hide()
                self.cust_no_pending_box.show()
            else:
                self.cust_pending_table.show()
                self.cust_no_pending_box.hide()
                row = 0
                # First sales
                for s in sales:
                    item_no = QTableWidgetItem(str(s.invoice_number))
                    item_no.setData(Qt.UserRole, {"type": "sale", "id": s.id})
                    item_no.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    font_no = item_no.font()
                    font_no.setBold(True)
                    item_no.setFont(font_no)
                    self.cust_pending_table.setItem(row, 0, item_no)

                    d_str = s.date.strftime("%d-%m-%Y") if s.date else "-"
                    item_date = QTableWidgetItem(d_str)
                    item_date.setTextAlignment(Qt.AlignCenter)
                    self.cust_pending_table.setItem(row, 1, item_date)

                    item_type = QTableWidgetItem("Sales Invoice")
                    item_type.setTextAlignment(Qt.AlignCenter)
                    item_type.setForeground(Qt.darkBlue)
                    self.cust_pending_table.setItem(row, 2, item_type)

                    item_tot = QTableWidgetItem(f"₹{format_inr(s.total_amount)}")
                    item_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.cust_pending_table.setItem(row, 3, item_tot)

                    item_paid = QTableWidgetItem(f"₹{format_inr(s.paid_amount)}")
                    item_paid.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.cust_pending_table.setItem(row, 4, item_paid)

                    item_bal = QTableWidgetItem(f"₹{format_inr(s.balance_receivable)}")
                    item_bal.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    item_bal.setForeground(Qt.red)
                    font_bal = item_bal.font()
                    font_bal.setBold(True)
                    item_bal.setFont(font_bal)
                    self.cust_pending_table.setItem(row, 5, item_bal)

                    # Action Button: Collect
                    action_btn = QPushButton("Collect")
                    action_btn.setCursor(Qt.PointingHandCursor)
                    action_btn.setFixedHeight(28)
                    action_btn.setStyleSheet("""
                        QPushButton {
                            background-color: #22c55e;
                            color: #ffffff;
                            border: none;
                            border-radius: 6px;
                            padding: 3px 14px;
                            font-size: 11.5px;
                            font-weight: bold;
                        }
                        QPushButton:hover {
                            background-color: #16a34a;
                            color: #ffffff;
                        }
                    """)
                    action_btn.clicked.connect(lambda ch, sid=s.id: self.select_cust_sale_or_job("sale", sid))

                    btn_widget = QWidget()
                    btn_widget.setStyleSheet("background: transparent;")
                    btn_layout = QHBoxLayout(btn_widget)
                    btn_layout.setContentsMargins(6, 2, 6, 2)
                    btn_layout.setAlignment(Qt.AlignCenter)
                    btn_layout.addWidget(action_btn)
                    self.cust_pending_table.setCellWidget(row, 6, btn_widget)
                    row += 1

                # Then repair jobs
                for j in jobs:
                    item_no = QTableWidgetItem(str(j.job_number))
                    item_no.setData(Qt.UserRole, {"type": "job", "id": j.id})
                    item_no.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    font_no = item_no.font()
                    font_no.setBold(True)
                    item_no.setFont(font_no)
                    self.cust_pending_table.setItem(row, 0, item_no)

                    d_str = j.created_at.strftime("%d-%m-%Y") if j.created_at else "-"
                    item_date = QTableWidgetItem(d_str)
                    item_date.setTextAlignment(Qt.AlignCenter)
                    self.cust_pending_table.setItem(row, 1, item_date)

                    item_type = QTableWidgetItem("Repair Job")
                    item_type.setTextAlignment(Qt.AlignCenter)
                    item_type.setForeground(Qt.darkMagenta)
                    self.cust_pending_table.setItem(row, 2, item_type)

                    tot_est = float(j.total_amount or 0.0) or ((j.advance_payment or 0.0) + (j.balance or 0.0))
                    item_tot = QTableWidgetItem(f"₹{format_inr(tot_est)}")
                    item_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.cust_pending_table.setItem(row, 3, item_tot)

                    item_paid = QTableWidgetItem(f"₹{format_inr((j.paid_amount or j.advance_payment or 0.0))}")
                    item_paid.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.cust_pending_table.setItem(row, 4, item_paid)

                    item_bal = QTableWidgetItem(f"₹{format_inr(j.balance)}")
                    item_bal.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    item_bal.setForeground(Qt.red)
                    font_bal = item_bal.font()
                    font_bal.setBold(True)
                    item_bal.setFont(font_bal)
                    self.cust_pending_table.setItem(row, 5, item_bal)

                    action_btn = QPushButton("Collect")
                    action_btn.setCursor(Qt.PointingHandCursor)
                    action_btn.setFixedHeight(28)
                    action_btn.setStyleSheet("""
                        QPushButton {
                            background-color: #22c55e;
                            color: #ffffff;
                            border: none;
                            border-radius: 6px;
                            padding: 3px 14px;
                            font-size: 11.5px;
                            font-weight: bold;
                        }
                        QPushButton:hover {
                            background-color: #16a34a;
                            color: #ffffff;
                        }
                    """)
                    action_btn.clicked.connect(lambda ch, jid=j.id: self.select_cust_sale_or_job("job", jid))

                    btn_widget = QWidget()
                    btn_widget.setStyleSheet("background: transparent;")
                    btn_layout = QHBoxLayout(btn_widget)
                    btn_layout.setContentsMargins(6, 2, 6, 2)
                    btn_layout.setAlignment(Qt.AlignCenter)
                    btn_layout.addWidget(action_btn)
                    self.cust_pending_table.setCellWidget(row, 6, btn_widget)
                    row += 1

            # 3. Fetch Customer Payment/Collection Vouchers History
            vouchers = session.query(Payment).filter(
                Payment.party_type == 'customer',
                Payment.party_id == cust_id
            ).order_by(Payment.date.desc(), Payment.id.desc()).all()

            self.cust_vouchers_table.setRowCount(len(vouchers))
            for r, v in enumerate(vouchers):
                item_v = QTableWidgetItem(f"REC-{v.id:04d}")
                item_v.setTextAlignment(Qt.AlignCenter)
                font_v = item_v.font()
                font_v.setBold(True)
                item_v.setFont(font_v)
                self.cust_vouchers_table.setItem(r, 0, item_v)

                v_date = v.date.strftime("%d-%m-%Y") if v.date else "-"
                item_d = QTableWidgetItem(v_date)
                item_d.setTextAlignment(Qt.AlignCenter)
                self.cust_vouchers_table.setItem(r, 1, item_d)

                item_m = QTableWidgetItem(v.payment_mode or "-")
                item_m.setTextAlignment(Qt.AlignCenter)
                self.cust_vouchers_table.setItem(r, 2, item_m)

                item_a = QTableWidgetItem(f"₹{format_inr(v.amount)}")
                item_a.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                item_a.setForeground(Qt.darkGreen)
                font_a = item_a.font()
                font_a.setBold(True)
                item_a.setFont(font_a)
                self.cust_vouchers_table.setItem(r, 3, item_a)

                ref_txt = "General Collection"
                if v.sales_id:
                    s_master = session.query(SalesMaster).get(v.sales_id)
                    ref_txt = f"Invoice: {s_master.invoice_number}" if s_master else f"Sales #{v.sales_id}"
                elif v.job_id:
                    j_master = session.query(ServiceJob).get(v.job_id)
                    ref_txt = f"Job Card: {j_master.job_number}" if j_master else f"Job #{v.job_id}"
                item_ref = QTableWidgetItem(ref_txt)
                item_ref.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                self.cust_vouchers_table.setItem(r, 4, item_ref)

                item_rem = QTableWidgetItem(v.remarks or "-")
                item_rem.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                self.cust_vouchers_table.setItem(r, 5, item_rem)

            self.cust_helper_stack.setCurrentIndex(1)
        except Exception as e:
            print(f"Error loading customer ledger page: {e}")
        finally:
            session.close()

    def load_customer_bill_page(self, selection):
        if not selection or not isinstance(selection, dict):
            return
        item_type = selection.get("type")
        item_id = selection.get("id")

        session = Session()
        try:
            from models import SalesMaster, ServiceJob
            if item_type == "sale":
                s = session.query(SalesMaster).get(item_id)
                if not s:
                    return

                self.cust_bill_title.setText(f"Sales Invoice #{s.invoice_number}")

                # Status Badge
                if s.balance_receivable <= 0:
                    self.cust_bill_status_badge.setText("FULL PAID")
                    self.cust_bill_status_badge.setStyleSheet("background-color: #dcfce7; color: #166534; font-size: 11.5px; font-weight: 800; padding: 4px 10px; border-radius: 6px; border: 1px solid #86efac;")
                elif s.paid_amount > 0:
                    self.cust_bill_status_badge.setText("PARTIALLY PAID")
                    self.cust_bill_status_badge.setStyleSheet("background-color: #fef9c3; color: #854d0e; font-size: 11.5px; font-weight: 800; padding: 4px 10px; border-radius: 6px; border: 1px solid #fde047;")
                else:
                    self.cust_bill_status_badge.setText("UNPAID")
                    self.cust_bill_status_badge.setStyleSheet("background-color: #fef2f2; color: #dc2626; font-size: 11.5px; font-weight: 800; padding: 4px 10px; border-radius: 6px; border: 1px solid #fecaca;")

                # KPI Cards
                self.cust_kpi_date.setText(s.date.strftime("%d-%m-%Y") if s.date else "-")
                self.cust_kpi_total.setText(f"₹{format_inr(s.total_amount)}")
                self.cust_kpi_paid.setText(f"₹{format_inr(s.paid_amount)}")
                self.cust_kpi_balance.setText(f"₹{format_inr(s.balance_receivable)}")

                payments = session.query(Payment).filter(
                    Payment.party_type == 'customer',
                    Payment.sales_id == s.id
                ).order_by(Payment.date.asc(), Payment.id.asc()).all()

                has_initial = s.paid_amount > 0 and len(payments) == 0
                total_rows = len(payments) + (1 if has_initial else 0)
                self.cust_bill_ledger_table.setRowCount(max(1, total_rows))

                row = 0
                if has_initial:
                    d_str = s.date.strftime("%d-%m-%Y") if s.date else "-"
                    self.cust_bill_ledger_table.setItem(row, 0, QTableWidgetItem(d_str))
                    self.cust_bill_ledger_table.setItem(row, 1, QTableWidgetItem("Invoice Down-Payment"))
                    self.cust_bill_ledger_table.setItem(row, 2, QTableWidgetItem("Down-Payment"))
                    item_amt = QTableWidgetItem(f"₹{format_inr(s.paid_amount)}")
                    item_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    item_amt.setForeground(Qt.darkGreen)
                    self.cust_bill_ledger_table.setItem(row, 3, item_amt)
                    self.cust_bill_ledger_table.setItem(row, 4, QTableWidgetItem("Initial payment recorded at sales checkout"))
                    row += 1

                for p in payments:
                    d_str = p.date.strftime("%d-%m-%Y") if p.date else "-"
                    self.cust_bill_ledger_table.setItem(row, 0, QTableWidgetItem(d_str))
                    self.cust_bill_ledger_table.setItem(row, 1, QTableWidgetItem(f"Receipt REC-{p.id:04d}"))
                    self.cust_bill_ledger_table.setItem(row, 2, QTableWidgetItem(p.payment_mode or "-"))
                    item_amt = QTableWidgetItem(f"₹{format_inr(p.amount)}")
                    item_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    item_amt.setForeground(Qt.darkGreen)
                    self.cust_bill_ledger_table.setItem(row, 3, item_amt)
                    self.cust_bill_ledger_table.setItem(row, 4, QTableWidgetItem(p.remarks or "Collection receipt"))
                    row += 1

                if total_rows == 0:
                    d_str = s.date.strftime("%d-%m-%Y") if s.date else "-"
                    self.cust_bill_ledger_table.setItem(0, 0, QTableWidgetItem(d_str))
                    self.cust_bill_ledger_table.setItem(0, 1, QTableWidgetItem("Sales Invoice Created"))
                    self.cust_bill_ledger_table.setItem(0, 2, QTableWidgetItem("Credit"))
                    item_amt = QTableWidgetItem("₹0.00")
                    item_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.cust_bill_ledger_table.setItem(0, 3, item_amt)
                    self.cust_bill_ledger_table.setItem(0, 4, QTableWidgetItem("Pending collection (no payments recorded yet)"))

            elif item_type == "job":
                j = session.query(ServiceJob).get(item_id)
                if not j:
                    return

                self.cust_bill_title.setText(f"Repair Job Card #{j.job_number} ({j.device_model})")

                # Status Badge
                paid_job_amt = float(j.paid_amount or j.advance_payment or 0.0)
                if j.balance <= 0:
                    self.cust_bill_status_badge.setText("FULL PAID")
                    self.cust_bill_status_badge.setStyleSheet("background-color: #dcfce7; color: #166534; font-size: 11.5px; font-weight: 800; padding: 4px 10px; border-radius: 6px; border: 1px solid #86efac;")
                elif paid_job_amt > 0:
                    self.cust_bill_status_badge.setText("PARTIALLY PAID")
                    self.cust_bill_status_badge.setStyleSheet("background-color: #fef9c3; color: #854d0e; font-size: 11.5px; font-weight: 800; padding: 4px 10px; border-radius: 6px; border: 1px solid #fde047;")
                else:
                    self.cust_bill_status_badge.setText("UNPAID")
                    self.cust_bill_status_badge.setStyleSheet("background-color: #fef2f2; color: #dc2626; font-size: 11.5px; font-weight: 800; padding: 4px 10px; border-radius: 6px; border: 1px solid #fecaca;")

                tot_cost = float(j.total_amount or 0.0) or ((j.advance_payment or 0.0) + (j.balance or 0.0))
                self.cust_kpi_date.setText(j.created_at.strftime("%d-%m-%Y") if j.created_at else "-")
                self.cust_kpi_total.setText(f"₹{format_inr(tot_cost)}")
                self.cust_kpi_paid.setText(f"₹{format_inr(paid_job_amt)}")
                self.cust_kpi_balance.setText(f"₹{format_inr(j.balance)}")

                payments = session.query(Payment).filter(
                    Payment.party_type == 'customer',
                    Payment.job_id == j.id
                ).order_by(Payment.date.asc(), Payment.id.asc()).all()

                has_initial = (j.advance_payment or 0.0) > 0 and not any("Advance" in (px.remarks or "") for px in payments)
                total_rows = len(payments) + (1 if has_initial else 0)
                self.cust_bill_ledger_table.setRowCount(max(1, total_rows))

                row = 0
                if has_initial:
                    d_str = j.created_at.strftime("%d-%m-%Y") if j.created_at else "-"
                    self.cust_bill_ledger_table.setItem(row, 0, QTableWidgetItem(d_str))
                    self.cust_bill_ledger_table.setItem(row, 1, QTableWidgetItem("Initial Advance Deposit"))
                    self.cust_bill_ledger_table.setItem(row, 2, QTableWidgetItem("Advance"))
                    item_amt = QTableWidgetItem(f"₹{format_inr(j.advance_payment)}")
                    item_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    item_amt.setForeground(Qt.darkGreen)
                    self.cust_bill_ledger_table.setItem(row, 3, item_amt)
                    self.cust_bill_ledger_table.setItem(row, 4, QTableWidgetItem(f"Device booking advance for {j.device_model}"))
                    row += 1

                for p in payments:
                    d_str = p.date.strftime("%d-%m-%Y") if p.date else "-"
                    self.cust_bill_ledger_table.setItem(row, 0, QTableWidgetItem(d_str))
                    self.cust_bill_ledger_table.setItem(row, 1, QTableWidgetItem(f"Receipt REC-{p.id:04d}"))
                    self.cust_bill_ledger_table.setItem(row, 2, QTableWidgetItem(p.payment_mode or "-"))
                    item_amt = QTableWidgetItem(f"₹{format_inr(p.amount)}")
                    item_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    item_amt.setForeground(Qt.darkGreen)
                    self.cust_bill_ledger_table.setItem(row, 3, item_amt)
                    self.cust_bill_ledger_table.setItem(row, 4, QTableWidgetItem(p.remarks or "Job collection payment"))
                    row += 1

                if total_rows == 0:
                    d_str = j.created_at.strftime("%d-%m-%Y") if j.created_at else "-"
                    self.cust_bill_ledger_table.setItem(0, 0, QTableWidgetItem(d_str))
                    self.cust_bill_ledger_table.setItem(0, 1, QTableWidgetItem("Service Job Created"))
                    self.cust_bill_ledger_table.setItem(0, 2, QTableWidgetItem("Unpaid"))
                    item_amt = QTableWidgetItem("₹0.00")
                    item_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.cust_bill_ledger_table.setItem(0, 3, item_amt)
                    self.cust_bill_ledger_table.setItem(0, 4, QTableWidgetItem("Pending completion / customer collection"))

            self.update_cust_live_calc()
            self.cust_helper_stack.setCurrentIndex(2)
        except Exception as e:
            print(f"Error loading customer bill page: {e}")
        finally:
            session.close()

    def check_s_supplier_match(self):
        text = self.s_supplier_combo.currentText().strip()
        if not text or text == "-- Select Supplier --":
            self.add_s_supp_btn.hide()
            return
        
        matched = False
        for i in range(self.s_supplier_combo.count()):
            item_text = self.s_supplier_combo.itemText(i).strip()
            if item_text and item_text != "-- Select Supplier --" and item_text.lower() == text.lower():
                matched = True
                if self.s_supplier_combo.currentIndex() != i:
                    self.s_supplier_combo.blockSignals(True)
                    self.s_supplier_combo.setCurrentIndex(i)
                    self.s_supplier_combo.blockSignals(False)
                    self.update_supp_outstanding_lbl()
                break
        
        if not matched:
            self.add_s_supp_btn.show()
        else:
            self.add_s_supp_btn.hide()

    def handle_add_s_supplier_click(self):
        from ui.masters.suppliers import SupplierDialog
        typed_text = self.s_supplier_combo.currentText().strip()
        if typed_text == "-- Select Supplier --":
            typed_text = ""
        dlg = SupplierDialog(initial_name=typed_text, parent=self)
        if dlg.exec() == QDialog.Accepted and hasattr(dlg, 'saved_supplier_id'):
            self.refresh_data()
            for idx in range(self.s_supplier_combo.count()):
                if self.s_supplier_combo.itemData(idx) == dlg.saved_supplier_id:
                    self.s_supplier_combo.setCurrentIndex(idx)
                    break

    def update_supp_outstanding_lbl(self):
        supp_id = self.s_supplier_combo.currentData()
        if supp_id and hasattr(self, 'suppliers_cache') and supp_id in self.suppliers_cache:
            session = Session()
            try:
                latest_supp = session.query(Supplier).get(supp_id)
                if latest_supp:
                    self.s_outstanding_lbl.setText(f"Current Outstanding: ₹{format_inr(latest_supp.outstanding_balance)}")
            finally:
                session.close()
            self.populate_supp_purchases()
            purchase_id = self.s_purchase_combo.currentData()
            if purchase_id:
                self.load_bill_ledger_page(purchase_id)
            else:
                self.load_supplier_ledger_page(supp_id)
        else:
            self.s_outstanding_lbl.setText("Current Outstanding: ₹0.00")
            self.populate_supp_purchases()
            if hasattr(self, 'supp_helper_stack'):
                self.supp_helper_stack.setCurrentIndex(0)

    def populate_supp_purchases(self):
        supp_id = self.s_supplier_combo.currentData()
        self.s_purchase_combo.blockSignals(True)
        self.s_purchase_combo.clear()
        self.s_purchase_combo.addItem("-- Pay Against General Outstanding --", None)
        if supp_id:
            session = Session()
            try:
                from models import PurchaseMaster
                purchases = session.query(PurchaseMaster).filter(
                    PurchaseMaster.supplier_id == supp_id,
                    PurchaseMaster.balance_payable > 0
                ).order_by(PurchaseMaster.date.desc(), PurchaseMaster.id.desc()).all()
                for p in purchases:
                    self.s_purchase_combo.addItem(f"{p.invoice_number} (Bal: ₹{format_inr(p.balance_payable)})", p.id)
            except Exception as e:
                print(f"Error loading supplier purchases: {e}")
            finally:
                session.close()
        self.s_purchase_combo.blockSignals(False)

    def handle_supp_purchase_selection(self):
        purchase_id = self.s_purchase_combo.currentData()
        if purchase_id:
            session = Session()
            try:
                from models import PurchaseMaster
                p = session.query(PurchaseMaster).get(purchase_id)
                if p:
                    self.s_amount.setValue(p.balance_payable)
            except Exception as e:
                print(f"Error reading purchase details: {e}")
            finally:
                session.close()
            self.load_bill_ledger_page(purchase_id)
        else:
            self.s_amount.setValue(0.0)
            supp_id = self.s_supplier_combo.currentData()
            if supp_id:
                self.load_supplier_ledger_page(supp_id)
            else:
                if hasattr(self, 'supp_helper_stack'):
                    self.supp_helper_stack.setCurrentIndex(0)

    def select_purchase_by_id(self, purchase_id):
        for idx in range(self.s_purchase_combo.count()):
            if self.s_purchase_combo.itemData(idx) == purchase_id:
                self.s_purchase_combo.setCurrentIndex(idx)
                break

    def handle_pending_row_double_clicked(self, row, col):
        item = self.supp_pending_table.item(row, 0)
        if item:
            purchase_id = item.data(Qt.UserRole)
            if purchase_id:
                self.select_purchase_by_id(purchase_id)

    def load_supplier_ledger_page(self, supp_id):
        if not supp_id:
            if hasattr(self, 'supp_helper_stack'):
                self.supp_helper_stack.setCurrentIndex(0)
            return

        session = Session()
        try:
            from models import PurchaseMaster, Supplier, Payment, BankAccount
            supp = session.query(Supplier).get(supp_id)
            if not supp:
                if hasattr(self, 'supp_helper_stack'):
                    self.supp_helper_stack.setCurrentIndex(0)
                return

            self.supp_pending_title.setText(f"📋 Pending Bills — {supp.name}")
            self.supp_pending_total_chip.setText(f"Total Due: ₹{format_inr(supp.outstanding_balance)}")

            # 1. Fetch pending purchases
            purchases = session.query(PurchaseMaster).filter(
                PurchaseMaster.supplier_id == supp_id,
                PurchaseMaster.balance_payable > 0
            ).order_by(PurchaseMaster.date.desc(), PurchaseMaster.id.desc()).all()

            self.supp_pending_count_chip.setText(f"{len(purchases)} Open Bills")

            self.supp_pending_table.setRowCount(len(purchases))
            if len(purchases) == 0:
                self.supp_pending_table.hide()
                self.supp_no_pending_box.show()
            else:
                self.supp_pending_table.show()
                self.supp_no_pending_box.hide()
                for row, p in enumerate(purchases):
                    # Bill #
                    item_no = QTableWidgetItem(str(p.invoice_number))
                    item_no.setData(Qt.UserRole, p.id)
                    item_no.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    font_no = item_no.font()
                    font_no.setBold(True)
                    item_no.setFont(font_no)
                    self.supp_pending_table.setItem(row, 0, item_no)

                    # Date
                    d_str = p.date.strftime("%d-%m-%Y") if p.date else "-"
                    item_date = QTableWidgetItem(d_str)
                    item_date.setTextAlignment(Qt.AlignCenter)
                    self.supp_pending_table.setItem(row, 1, item_date)

                    # Total Bill
                    item_tot = QTableWidgetItem(f"₹{format_inr(p.total_amount)}")
                    item_tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.supp_pending_table.setItem(row, 2, item_tot)

                    # Paid
                    item_paid = QTableWidgetItem(f"₹{format_inr(p.paid_amount)}")
                    item_paid.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.supp_pending_table.setItem(row, 3, item_paid)

                    # Balance
                    item_bal = QTableWidgetItem(f"₹{format_inr(p.balance_payable)}")
                    item_bal.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    item_bal.setForeground(Qt.red)
                    font_bal = item_bal.font()
                    font_bal.setBold(True)
                    item_bal.setFont(font_bal)
                    self.supp_pending_table.setItem(row, 4, item_bal)

                    # Action Button: Pay Bill (generously sized and centered)
                    action_btn = QPushButton("Pay Bill")
                    action_btn.setCursor(Qt.PointingHandCursor)
                    action_btn.setFixedHeight(28)
                    action_btn.setStyleSheet("""
                        QPushButton {
                            background-color: #22c55e;
                            color: #ffffff;
                            border: none;
                            border-radius: 6px;
                            padding: 3px 14px;
                            font-size: 11.5px;
                            font-weight: bold;
                        }
                        QPushButton:hover {
                            background-color: #16a34a;
                            color: #ffffff;
                        }
                    """)
                    action_btn.clicked.connect(lambda ch, pid=p.id: self.select_purchase_by_id(pid))

                    btn_widget = QWidget()
                    btn_widget.setStyleSheet("background: transparent;")
                    btn_layout = QHBoxLayout(btn_widget)
                    btn_layout.setContentsMargins(6, 2, 6, 2)
                    btn_layout.setAlignment(Qt.AlignCenter)
                    btn_layout.addWidget(action_btn)
                    self.supp_pending_table.setCellWidget(row, 5, btn_widget)

            # 2. Fetch Supplier Payment Vouchers History
            vouchers = session.query(Payment).filter(
                Payment.party_type == 'supplier',
                Payment.party_id == supp_id
            ).order_by(Payment.date.desc(), Payment.id.desc()).all()

            self.supp_vouchers_table.setRowCount(len(vouchers))
            for row, v in enumerate(vouchers):
                # Voucher #
                v_item = QTableWidgetItem(f"PAY-{v.id:04d}")
                v_item.setTextAlignment(Qt.AlignCenter)
                self.supp_vouchers_table.setItem(row, 0, v_item)
                # Date
                v_date = v.date.strftime("%d-%m-%Y") if v.date else "-"
                d_item = QTableWidgetItem(v_date)
                d_item.setTextAlignment(Qt.AlignCenter)
                self.supp_vouchers_table.setItem(row, 1, d_item)
                # Mode
                mode_str = v.payment_mode
                if v.payment_mode == 'Bank' and v.bank_account:
                    mode_str += f" ({v.bank_account.bank_name})"
                self.supp_vouchers_table.setItem(row, 2, QTableWidgetItem(mode_str))
                # Amount
                item_v_amt = QTableWidgetItem(f"₹{format_inr(v.amount)}")
                item_v_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                item_v_amt.setForeground(Qt.darkGreen)
                font_v = item_v_amt.font()
                font_v.setBold(True)
                item_v_amt.setFont(font_v)
                self.supp_vouchers_table.setItem(row, 3, item_v_amt)
                # Bill Reference
                bill_ref = v.purchase.invoice_number if v.purchase else "General On-Account"
                self.supp_vouchers_table.setItem(row, 4, QTableWidgetItem(bill_ref))
                # Remarks
                self.supp_vouchers_table.setItem(row, 5, QTableWidgetItem(v.remarks or "-"))

            self.supp_helper_stack.setCurrentIndex(1)
        except Exception as e:
            print(f"Error loading supplier ledger page: {e}")
        finally:
            session.close()

    def load_bill_ledger_page(self, purchase_id):
        if not purchase_id:
            supp_id = self.s_supplier_combo.currentData()
            self.load_supplier_ledger_page(supp_id)
            return

        session = Session()
        try:
            from models import PurchaseMaster, Payment, BankAccount
            p = session.query(PurchaseMaster).get(purchase_id)
            if not p:
                supp_id = self.s_supplier_combo.currentData()
                self.load_supplier_ledger_page(supp_id)
                return

            # Update Header & KPI cards
            self.supp_bill_title.setText(f"📖 Bill Payment Ledger: {p.invoice_number}")
            self.bill_kpi_date.setText(p.date.strftime("%d-%m-%Y") if p.date else "-")
            self.bill_kpi_total.setText(f"₹{format_inr(p.total_amount)}")
            self.bill_kpi_paid.setText(f"₹{format_inr(p.paid_amount)}")
            self.bill_kpi_balance.setText(f"₹{format_inr(p.balance_payable)}")

            # Status Badge
            if p.balance_payable <= 0.001:
                self.bill_status_badge.setText("PAID IN FULL ✓")
                self.bill_status_badge.setStyleSheet("""
                    background-color: #f0fdf4; color: #16a34a; font-size: 11.5px; font-weight: 800;
                    padding: 4px 10px; border-radius: 6px; border: 1px solid #bbf7d0;
                """)
            elif p.paid_amount > 0:
                self.bill_status_badge.setText("PARTIALLY PAID")
                self.bill_status_badge.setStyleSheet("""
                    background-color: #fefce8; color: #ca8a04; font-size: 11.5px; font-weight: 800;
                    padding: 4px 10px; border-radius: 6px; border: 1px solid #fef08a;
                """)
            else:
                self.bill_status_badge.setText("UNPAID")
                self.bill_status_badge.setStyleSheet("""
                    background-color: #fef2f2; color: #dc2626; font-size: 11.5px; font-weight: 800;
                    padding: 4px 10px; border-radius: 6px; border: 1px solid #fecaca;
                """)

            # Fetch payment records specifically for this purchase
            vouchers = session.query(Payment).filter(
                Payment.purchase_id == purchase_id
            ).order_by(Payment.date.asc(), Payment.id.asc()).all()

            # Check if there was an initial downpayment when the invoice was recorded
            voucher_sum = sum(v.amount for v in vouchers)
            initial_down_payment = max(0.0, p.paid_amount - voucher_sum)

            entries = []
            if initial_down_payment > 0.001:
                entries.append({
                    "date": p.date.strftime("%d-%m-%Y") if p.date else "-",
                    "ref": "Initial Payment (Purchase Entry)",
                    "mode": "Cash / Bank (Bill Recording)",
                    "amount": initial_down_payment,
                    "remarks": "Paid at the time of purchase invoice creation"
                })

            for v in vouchers:
                mode_str = v.payment_mode
                if v.payment_mode == 'Bank' and v.bank_account:
                    mode_str += f" ({v.bank_account.bank_name})"
                entries.append({
                    "date": v.date.strftime("%d-%m-%Y") if v.date else "-",
                    "ref": f"Voucher #PAY-{v.id:04d}",
                    "mode": mode_str,
                    "amount": v.amount,
                    "remarks": v.remarks or "-"
                })

            if len(entries) == 0:
                self.supp_bill_ledger_table.setRowCount(1)
                item_empty = QTableWidgetItem("No payments recorded yet for this bill. Full balance is outstanding.")
                item_empty.setTextAlignment(Qt.AlignCenter)
                self.supp_bill_ledger_table.setItem(0, 0, item_empty)
                self.supp_bill_ledger_table.setSpan(0, 0, 1, 5)
            else:
                self.supp_bill_ledger_table.clearSpans()
                self.supp_bill_ledger_table.setRowCount(len(entries))
                for row, entry in enumerate(entries):
                    # Date
                    d_item = QTableWidgetItem(entry["date"])
                    d_item.setTextAlignment(Qt.AlignCenter)
                    self.supp_bill_ledger_table.setItem(row, 0, d_item)

                    # Ref / Type
                    r_item = QTableWidgetItem(entry["ref"])
                    r_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    font_r = r_item.font()
                    font_r.setBold(True)
                    r_item.setFont(font_r)
                    self.supp_bill_ledger_table.setItem(row, 1, r_item)

                    # Mode
                    m_item = QTableWidgetItem(entry["mode"])
                    m_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    self.supp_bill_ledger_table.setItem(row, 2, m_item)

                    # Amount
                    a_item = QTableWidgetItem(f"₹{format_inr(entry['amount'])}")
                    a_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    a_item.setForeground(Qt.darkGreen)
                    font_a = a_item.font()
                    font_a.setBold(True)
                    a_item.setFont(font_a)
                    self.supp_bill_ledger_table.setItem(row, 3, a_item)

                    # Remarks
                    rem_item = QTableWidgetItem(entry["remarks"])
                    rem_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    self.supp_bill_ledger_table.setItem(row, 4, rem_item)

            self.update_bill_live_calc()
            self.supp_helper_stack.setCurrentIndex(2)
        except Exception as e:
            print(f"Error loading bill ledger page: {e}")
        finally:
            session.close()

    def update_bill_live_calc(self):
        if not hasattr(self, 'supp_helper_stack') or self.supp_helper_stack.currentIndex() != 2:
            return
        purchase_id = self.s_purchase_combo.currentData()
        if not purchase_id:
            return

        session = Session()
        try:
            from models import PurchaseMaster
            p = session.query(PurchaseMaster).get(purchase_id)
            if not p:
                return

            pay_now = self.s_amount.value()
            bal = p.balance_payable
            rem = bal - pay_now

            if pay_now <= 0.001:
                self.bill_live_calc_lbl.setText(
                    f"Bill Balance: <b>₹{format_inr(bal)}</b> | Enter payment amount on the left to preview settlement."
                )
                self.bill_live_calc_lbl.setStyleSheet("font-size: 12.5px; color: #334155; font-weight: 500;")
            elif rem < -0.01:
                self.bill_live_calc_lbl.setText(
                    f"⚠️ <b>Warning:</b> Paying <b>₹{format_inr(pay_now)}</b> exceeds bill balance (₹{format_inr(bal)}) by <b>₹{format_inr(abs(rem))}</b>!"
                )
                self.bill_live_calc_lbl.setStyleSheet("font-size: 12.5px; color: #dc2626; font-weight: 500;")
            elif abs(rem) <= 0.01:
                self.bill_live_calc_lbl.setText(
                    f"🎉 <b>Full Settlement!</b> Paying <b>₹{format_inr(pay_now)}</b> will clear this bill completely (Remaining: <b>₹0.00</b>)."
                )
                self.bill_live_calc_lbl.setStyleSheet("font-size: 12.5px; color: #166534; font-weight: 500;")
            else:
                self.bill_live_calc_lbl.setText(
                    f"Paying <b>₹{format_inr(pay_now)}</b> now → Remaining Balance will be <b style='color: #ef4444;'>₹{format_inr(rem)}</b>."
                )
                self.bill_live_calc_lbl.setStyleSheet("font-size: 12.5px; color: #334155; font-weight: 500;")
        except Exception as e:
            print(f"Error in live calc: {e}")
        finally:
            session.close()

    def save_customer_collection(self):
        cust_id = self.c_customer_combo.currentData()
        amount = self.c_amount.value()
        mode = self.c_mode.currentText()
        bank_id = self.c_bank.currentData() if mode == "Bank" else None
        remarks = self.c_remarks.text().strip() or None
        selection = self.c_sales_combo.currentData()
        sales_id = None
        job_id = None
        if isinstance(selection, dict):
            if selection.get("type") == "sale":
                sales_id = selection["id"]
            elif selection.get("type") == "job":
                job_id = selection["id"]
        elif selection:
            sales_id = selection

        if not cust_id:
            QMessageBox.warning(self, "Validation Error", "Please select a Customer.")
            return

        if amount <= 0:
            QMessageBox.warning(self, "Validation Error", "Please enter an amount greater than zero.")
            return

        date_q = self.c_date.date()
        tx_date = datetime.date(date_q.year(), date_q.month(), date_q.day())
        from database import validate_period_open
        ok_p, msg_p = validate_period_open(tx_date)
        if not ok_p:
            QMessageBox.warning(self, "Period Locked", msg_p)
            return

        session = Session()
        try:
            from models import SalesMaster, ServiceJob
            s = None
            j = None
            if sales_id:
                s = session.query(SalesMaster).get(sales_id)
                if s:
                    if amount > s.balance_receivable + 0.01:
                        QMessageBox.warning(self, "Validation Error", f"Collection amount (₹{format_inr(amount)}) cannot exceed the invoice's pending balance (₹{format_inr(s.balance_receivable)}).")
                        session.close()
                        return
                    s.balance_receivable -= amount
                    s.paid_amount += amount
            elif job_id:
                j = session.query(ServiceJob).get(job_id)
                if j:
                    if amount > j.balance + 0.01:
                        QMessageBox.warning(self, "Validation Error", f"Collection amount (₹{format_inr(amount)}) cannot exceed the job card's pending balance (₹{format_inr(j.balance)}).")
                        session.close()
                        return
                    j.balance -= amount
                    j.paid_amount += amount

            # 1. Update Customer outstanding
            cust = session.query(Customer).get(cust_id)
            cust.outstanding_balance -= amount

            # 2. Add Payment record
            payment = Payment(
                date=tx_date, party_type='customer', party_id=cust_id,
                amount=amount, payment_mode=mode, bank_id=bank_id,
                sales_id=sales_id, job_id=job_id, remarks=remarks
            )
            session.add(payment)
            session.flush() # Generate payment.id

            # 3. Log Cash/Bank Ledger
            if s:
                desc = f"Collection from customer {cust.name} against invoice {s.invoice_number}. Details: {remarks or '-'}"
            elif j:
                desc = f"Collection from customer {cust.name} against repair job card {j.job_number}. Details: {remarks or '-'}"
            else:
                desc = f"Collection from customer {cust.name}. Details: {remarks or '-'}"

            if mode == 'Cash':
                tx = CashTransaction(
                    date=tx_date, transaction_type='in', amount=amount,
                    source_type='payment', source_id=payment.id, description=desc
                )
                session.add(tx)
            else:
                tx = BankTransaction(
                    date=tx_date, transaction_type='deposit', account_id=bank_id,
                    amount=amount, source_type='payment', source_id=payment.id, description=desc
                )
                session.add(tx)
                
                # Update bank balance
                bank = session.query(BankAccount).get(bank_id)
                if bank:
                    bank.balance += amount

            from database import record_audit_log
            from utils.accounting import post_payment_voucher
            post_payment_voucher(session, payment)
            record_audit_log(session, "CUSTOMER_COLLECTION", "Payment", entity_id=payment.id, summary=f"Customer Receipt ₹{amount:.2f} ({mode})")

            session.commit()
            if s:
                QMessageBox.information(self, "Success", f"Received ₹{amount:.2f} from customer {cust.name} against invoice {s.invoice_number}.")
            else:
                QMessageBox.information(self, "Success", f"Received ₹{amount:.2f} from customer {cust.name}.")
            
            # Reset values
            self.c_amount.setValue(0.0)
            self.c_remarks.clear()
            self.refresh_data()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to save customer collection: {e}")
        finally:
            session.close()

    def save_supplier_payment(self):
        supp_id = self.s_supplier_combo.currentData()
        amount = self.s_amount.value()
        mode = self.s_mode.currentText()
        bank_id = self.s_bank.currentData() if mode == "Bank" else None
        remarks = self.s_remarks.text().strip() or None
        purchase_id = self.s_purchase_combo.currentData()

        if not supp_id:
            QMessageBox.warning(self, "Validation Error", "Please select a Supplier.")
            return

        if amount <= 0:
            QMessageBox.warning(self, "Validation Error", "Please enter an amount greater than zero.")
            return

        date_q = self.s_date.date()
        tx_date = datetime.date(date_q.year(), date_q.month(), date_q.day())
        from database import validate_period_open
        ok_p, msg_p = validate_period_open(tx_date)
        if not ok_p:
            QMessageBox.warning(self, "Period Locked", msg_p)
            return

        session = Session()
        try:
            # Check bank balance if paying from bank
            if mode == "Bank":
                bank = session.query(BankAccount).get(bank_id)
                if not bank:
                    QMessageBox.warning(self, "Bank Required", "Selected Bank Account not found.")
                    session.close()
                    return
                if bank.balance < amount:
                    QMessageBox.warning(self, "Insufficient Funds", f"Insufficient bank balance in {bank.bank_name}. Available: ₹{bank.balance:.2f}")
                    session.close()
                    return

            from models import PurchaseMaster
            p = None
            if purchase_id:
                p = session.query(PurchaseMaster).get(purchase_id)
                if p:
                    if amount > p.balance_payable + 0.01:
                        QMessageBox.warning(self, "Validation Error", f"Payment amount (₹{format_inr(amount)}) cannot exceed the bill's pending balance (₹{format_inr(p.balance_payable)}).")
                        session.close()
                        return
                    p.balance_payable -= amount
                    p.paid_amount += amount

            # 1. Update Supplier outstanding
            supp = session.query(Supplier).get(supp_id)
            supp.outstanding_balance -= amount

            # 2. Add Payment record
            payment = Payment(
                date=tx_date, party_type='supplier', party_id=supp_id,
                amount=amount, payment_mode=mode, bank_id=bank_id,
                purchase_id=purchase_id, remarks=remarks
            )
            session.add(payment)
            session.flush() # Generate payment.id

            # 3. Log Cash/Bank Ledger
            if p:
                desc = f"Payment to supplier {supp.name} against bill {p.invoice_number}. Details: {remarks or '-'}"
            else:
                desc = f"Payment to supplier {supp.name}. Details: {remarks or '-'}"

            if mode == 'Cash':
                tx = CashTransaction(
                    date=tx_date, transaction_type='out', amount=amount,
                    source_type='payment', source_id=payment.id, description=desc
                )
                session.add(tx)
            else:
                tx = BankTransaction(
                    date=tx_date, transaction_type='withdrawal', account_id=bank_id,
                    amount=amount, source_type='payment', source_id=payment.id, description=desc
                )
                session.add(tx)
                
                # Update bank balance
                bank = session.query(BankAccount).get(bank_id)
                if bank:
                    bank.balance -= amount

            from database import record_audit_log
            from utils.accounting import post_payment_voucher
            post_payment_voucher(session, payment)
            record_audit_log(session, "SUPPLIER_PAYMENT", "Payment", entity_id=payment.id, summary=f"Supplier Payment ₹{amount:.2f} ({mode})")

            session.commit()
            if p:
                QMessageBox.information(self, "Success", f"Paid ₹{amount:.2f} to supplier {supp.name} against bill {p.invoice_number}.")
            else:
                QMessageBox.information(self, "Success", f"Paid ₹{amount:.2f} to supplier {supp.name}.")
            
            # Reset values
            self.s_amount.setValue(0.0)
            self.s_remarks.clear()
            self.refresh_data()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to save supplier payment: {e}")
        finally:
            session.close()

    def view_payment_details(self, payment_id):
        session = Session()
        try:
            payment = session.query(Payment).get(payment_id)
            if not payment:
                QMessageBox.warning(self, "Error", "Payment record not found.")
                return

            dialog = QDialog(self)
            title = "Payment Receipt Details" if payment.party_type == 'customer' else "Payment Voucher Details"
            dialog.setWindowTitle(f"{title} - #{payment.id}")
            dialog.setMinimumSize(450, 350)
            
            dlg_layout = QVBoxLayout(dialog)
            
            info_frame = QFrame()
            info_frame.setProperty("class", "CardFrame")
            info_layout = QFormLayout(info_frame)
            
            # Fetch party details
            party_name = "-"
            party_mobile = "-"
            if payment.party_type == 'customer':
                party = session.query(Customer).get(payment.party_id)
                if party:
                    party_name = party.name
                    party_mobile = party.mobile
            else:
                party = session.query(Supplier).get(payment.party_id)
                if party:
                    party_name = party.name
                    party_mobile = party.mobile
                    
            info_layout.addRow("Receipt / Voucher ID:", QLabel(f"#{payment.id}"))
            info_layout.addRow("Date:", QLabel(payment.date.strftime("%Y-%m-%d")))
            info_layout.addRow("Party Type:", QLabel(payment.party_type.capitalize()))
            info_layout.addRow("Party Name:", QLabel(party_name))
            info_layout.addRow("Party Contact:", QLabel(party_mobile))
            info_layout.addRow("Amount Paid (₹):", QLabel(f"₹{format_inr(payment.amount)}"))
            info_layout.addRow("Payment Mode:", QLabel(payment.payment_mode))
            
            if payment.payment_mode == 'Bank' and payment.bank_id:
                bank = session.query(BankAccount).get(payment.bank_id)
                if bank:
                    info_layout.addRow("Bank Account:", QLabel(f"{bank.bank_name} ({bank.account_name})"))
                    
            if getattr(payment, 'job_id', None):
                from models import ServiceJob
                job_rec = session.query(ServiceJob).get(payment.job_id)
                if job_rec:
                    info_layout.addRow("Repair Job Card:", QLabel(f"{job_rec.job_number} ({job_rec.device_model})"))
            elif getattr(payment, 'sales_id', None):
                from models import SalesMaster
                s_rec = session.query(SalesMaster).get(payment.sales_id)
                if s_rec:
                    info_layout.addRow("Sales Invoice:", QLabel(f"{s_rec.invoice_number}"))
            info_layout.addRow("Remarks / Notes:", QLabel(payment.remarks or "-"))
            dlg_layout.addWidget(info_frame)
            
            # Bottom Buttons (Print & Close)
            btn_layout = QHBoxLayout()
            btn_layout.addStretch()
            
            btn_text = "Print Receipt" if payment.party_type == 'customer' else "Print Voucher"
            print_btn = QPushButton(btn_text)
            print_btn.clicked.connect(lambda: self.print_payment_receipt(payment_id))
            btn_layout.addWidget(print_btn)
            
            close_btn = QPushButton("Close")
            close_btn.setProperty("class", "btn-secondary")
            close_btn.clicked.connect(dialog.accept)
            btn_layout.addWidget(close_btn)
            
            dlg_layout.addLayout(btn_layout)
            
            dialog.exec()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to load payment details: {e}")
        finally:
            session.close()

    def print_payment_receipt(self, payment_id):
        session = Session()
        try:
            payment = session.query(Payment).get(payment_id)
            if not payment:
                QMessageBox.warning(self, "Error", "Payment record not found.")
                return
                
            # Retrieve Settings details
            s_name = session.query(Setting).filter_by(key='shop_name').first().value
            s_contact = session.query(Setting).filter_by(key='shop_contact').first().value
            s_address = session.query(Setting).filter_by(key='shop_address').first().value
            s_gst = session.query(Setting).filter_by(key='shop_gst').first().value

            # Fetch party details
            party_name = "-"
            party_mobile = "-"
            if payment.party_type == 'customer':
                party = session.query(Customer).get(payment.party_id)
                if party:
                    party_name = party.name
                    party_mobile = party.mobile
            else:
                party = session.query(Supplier).get(payment.party_id)
                if party:
                    party_name = party.name
                    party_mobile = party.mobile

            # Prepare PDF data
            pdf_data = {
                "shop_name": s_name,
                "shop_contact": s_contact,
                "shop_address": s_address,
                "shop_gst": s_gst,
                "payment_id": payment.id,
                "date": payment.date.strftime("%Y-%m-%d"),
                "party_type": payment.party_type,
                "party_name": party_name,
                "party_mobile": party_mobile,
                "amount": payment.amount,
                "payment_mode": payment.payment_mode,
                "remarks": payment.remarks
            }

            from database import get_company_invoices_dir
            inv_dir = get_company_invoices_dir()
            path = os.path.abspath(os.path.join(inv_dir, f"payment_{payment.id}.pdf"))
            generate_payment_pdf(pdf_data, path)
            
            QMessageBox.information(self, "Success", f"Payment PDF generated at:\n{path}")
            
            # Auto-open
            try:
                os.startfile(path)
            except Exception as e:
                print(f"Could not auto-open PDF: {e}")
                
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to print/generate PDF: {e}")
        finally:
            session.close()

    def delete_payment_record(self, payment_id):
        confirm = QMessageBox.question(
            self, "Confirm Delete", 
            "Are you sure you want to delete this payment record?\nThe party outstanding balance and ledger transactions will be reverted.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return
            
        session = Session()
        try:
            payment = session.query(Payment).get(payment_id)
            if not payment:
                QMessageBox.warning(self, "Error", "Payment record not found.")
                session.close()
                return

            from database import validate_period_open, record_audit_log
            from utils.accounting import delete_journal_voucher
            ok_p, msg_p = validate_period_open(payment.date, session=session)
            if not ok_p:
                QMessageBox.warning(self, "Period Locked", msg_p)
                session.close()
                return
                
            # 1. Revert party outstanding balance
            if payment.party_type == 'customer':
                cust = session.query(Customer).get(payment.party_id)
                if cust:
                    cust.outstanding_balance += payment.amount  # add back outstanding since payment is deleted
                if payment.sales_id:
                    from models import SalesMaster
                    s = session.query(SalesMaster).get(payment.sales_id)
                    if s:
                        s.balance_receivable += payment.amount
                        s.paid_amount -= payment.amount
                elif getattr(payment, 'job_id', None):
                    from models import ServiceJob
                    j_rec = session.query(ServiceJob).get(payment.job_id)
                    if j_rec:
                        j_rec.balance += payment.amount
                        j_rec.paid_amount -= payment.amount
            else:
                supp = session.query(Supplier).get(payment.party_id)
                if supp:
                    supp.outstanding_balance += payment.amount  # add back outstanding since payment is deleted
                if payment.purchase_id:
                    from models import PurchaseMaster
                    p = session.query(PurchaseMaster).get(payment.purchase_id)
                    if p:
                        p.balance_payable += payment.amount
                        p.paid_amount -= payment.amount
                    
            # 2. Revert/delete ledger entries (CashTransaction/BankTransaction)
            # Find by source_id first
            cash_txs = session.query(CashTransaction).filter_by(source_type='payment', source_id=payment.id).all()
            if not cash_txs and payment.payment_mode == 'Cash':
                # Fallback for legacy database entries without source_id
                tx_type = 'in' if payment.party_type == 'customer' else 'out'
                cash_txs = session.query(CashTransaction).filter(
                    CashTransaction.source_type == 'payment',
                    CashTransaction.transaction_type == tx_type,
                    CashTransaction.amount == payment.amount,
                    CashTransaction.date == payment.date
                ).all()
            for tx in cash_txs:
                session.delete(tx)
                
            bank_txs = session.query(BankTransaction).filter_by(source_type='payment', source_id=payment.id).all()
            if not bank_txs and payment.payment_mode == 'Bank':
                # Fallback for legacy database entries without source_id
                tx_type = 'deposit' if payment.party_type == 'customer' else 'withdrawal'
                bank_txs = session.query(BankTransaction).filter(
                    BankTransaction.source_type == 'payment',
                    BankTransaction.transaction_type == tx_type,
                    BankTransaction.amount == payment.amount,
                    BankTransaction.date == payment.date
                ).all()
            for tx in bank_txs:
                # Revert bank account balance
                bank = session.query(BankAccount).get(tx.account_id)
                if bank:
                    if tx.transaction_type == 'deposit':
                        bank.balance -= tx.amount
                    else:
                        bank.balance += tx.amount
                session.delete(tx)
                
            # 3. Delete Payment
            p_id = payment.id
            p_amt = payment.amount
            delete_journal_voucher(session, "payment", p_id)
            session.delete(payment)
            record_audit_log(session, "DELETE_PAYMENT", "Payment", entity_id=p_id, summary=f"Deleted Payment #{p_id} ₹{p_amt:.2f}")
            
            session.commit()
            QMessageBox.information(self, "Success", "Payment record deleted and related accounts reverted successfully.")
            self.refresh_data()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to delete payment record: {e}")
        finally:
            session.close()
