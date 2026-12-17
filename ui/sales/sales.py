import datetime
import os
import subprocess
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit, QComboBox, 
                             QDateEdit, QSpinBox, QDoubleSpinBox, QPushButton, QTableWidget, 
                             QTableWidgetItem, QHeaderView, QMessageBox, QFrame, QFormLayout, 
                             QFileDialog, QTabWidget, QDialog, QDialogButtonBox, QCompleter, QCheckBox)
from PySide6.QtCore import Qt, QDate, Signal, QEvent, QTimer, QSortFilterProxyModel
from PySide6.QtGui import QStandardItemModel, QStandardItem
from utils.formatters import (
    format_inr,
    get_state_from_gstin,
    calculate_gst_line,
    calculate_gst_inclusive_line,
    round_invoice_total,
    effective_sale_tax_mode,
)
from database import Session, Setting, get_godown_stock, adjust_godown_stock, get_default_godown, get_shop_stock, get_location_stock
from models import Customer, Product, BankAccount, SalesMaster, SalesItem, CashTransaction, BankTransaction, Category, Godown
from utils.pdf_generator import generate_sales_pdf
from utils.ui_helpers import enable_quick_add_auto_select, SearchableProductComboBox, SearchableComboBox, AutoClearSearchableComboBox, setup_wide_completer
from utils.unit_converter import get_product_unit_info, calculate_base_qty, get_available_product_units, convert_rate_between_units, format_stock_display


class SalesView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.invoice_items = []  # list of dicts: {"product_id": int, "name": str, "qty": int, "rate": float, "discount": float}
        self.editing_sales_id = None  # Tracks if we are editing an invoice
        self.products_cache = {}      # Cache of products to prevent early signal errors during reload
        self.gst_globally_enabled = False
        self.init_ui()
        self.refresh_data()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        # Tabs for operations
        self.tabs = QTabWidget()

        # Tab 1: New Invoice Entry
        self.entry_tab = QWidget()
        self.setup_entry_tab()
        self.tabs.addTab(self.entry_tab, "New Sales Invoice")

        # Tab 2: Sales Invoice History
        self.history_tab = QWidget()
        self.setup_history_tab()
        self.tabs.addTab(self.history_tab, "Sales Invoice History")

        # Tab 3 & 4: Sales Return Entry & History
        from ui.sales.sales_return import SalesReturnEntryWidget, SalesReturnHistoryWidget
        self.return_history_tab = SalesReturnHistoryWidget(self)
        self.return_entry_tab = SalesReturnEntryWidget(self, self.return_history_tab)
        self.tabs.addTab(self.return_entry_tab, "New Sales Return")
        self.tabs.addTab(self.return_history_tab, "Sales Return History")

        layout.addWidget(self.tabs)

    def setup_entry_tab(self):
        # Vertical stacked layout: Top = Block 1 (Sales Invoice Parameters), Bottom = Block 2 (Items Entry & Table)
        main_layout = QVBoxLayout(self.entry_tab)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        def make_field(label_text, widget, width=None, stretch=0):
            w = QWidget()
            vl = QVBoxLayout(w)
            vl.setContentsMargins(0, 0, 0, 0)
            vl.setSpacing(3)
            lbl_f = QLabel(label_text)
            lbl_f.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #475569;")
            vl.addWidget(lbl_f)
            vl.addWidget(widget)
            if width:
                w.setFixedWidth(width)
            return w

        input_style = "min-height: 28px; padding: 2px 8px;"

        # =========================================================================
        # BLOCK 1 (Top Block): Sales Invoice Parameters Card
        # =========================================================================
        top_panel = QFrame()
        top_panel.setProperty("class", "CardFrame")
        top_layout = QVBoxLayout(top_panel)
        top_layout.setContentsMargins(16, 12, 16, 12)
        top_layout.setSpacing(10)

        # Header Row
        top_title_row = QHBoxLayout()
        top_title_row.setContentsMargins(0, 0, 0, 0)
        title_lbl = QLabel("Sales Invoice Details")
        title_lbl.setStyleSheet("font-size: 14.5px; font-weight: bold; color: #0f172a;")
        top_title_row.addWidget(title_lbl)
        top_title_row.addStretch()
        self.tax_mode_label = QLabel("Tax Method:")
        self.tax_mode_label.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #475569;")
        self.tax_mode_combo = QComboBox()
        self.tax_mode_combo.addItem("Inclusive (Rate = Amt + Tax)", "inclusive")
        self.tax_mode_combo.addItem("Exclusive (Rate + Tax)", "exclusive")
        self.tax_mode_combo.setStyleSheet("QComboBox { min-height: 26px; max-height: 26px; padding: 2px 8px; font-size: 11.5px; }")
        self.tax_mode_combo.setMinimumWidth(195)
        self.tax_mode_combo.view().setMinimumWidth(215)
        self.tax_mode_combo.currentIndexChanged.connect(self.on_tax_mode_changed)
        top_title_row.addWidget(self.tax_mode_label)
        top_title_row.addWidget(self.tax_mode_combo)
        top_title_row.addSpacing(8)
        pdf_copies_lbl = QLabel("Print Copy:")
        pdf_copies_lbl.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #475569;")
        self.pdf_copies_combo = self._create_pdf_copies_combo()
        self.pdf_copies_combo.currentIndexChanged.connect(self.on_pdf_copies_changed)
        top_title_row.addWidget(pdf_copies_lbl)
        top_title_row.addWidget(self.pdf_copies_combo)
        top_title_row.addSpacing(8)
        self.dispatch_toggle_btn = QPushButton("▸ Dispatch / Order Details")
        self.dispatch_toggle_btn.setProperty("class", "btn-secondary")
        self.dispatch_toggle_btn.setCheckable(True)
        self.dispatch_toggle_btn.setStyleSheet("min-height: 26px; max-height: 26px; font-size: 11px; padding: 0px 10px;")
        self.dispatch_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.dispatch_toggle_btn.toggled.connect(self.toggle_dispatch_panel)
        top_title_row.addWidget(self.dispatch_toggle_btn)
        top_layout.addLayout(top_title_row)

        # Top Grid: Single Row: 5 Columns
        top_grid = QGridLayout()
        top_grid.setContentsMargins(0, 0, 0, 0)
        top_grid.setHorizontalSpacing(14)
        top_grid.setVerticalSpacing(8)

        top_grid.setColumnStretch(0, 1)
        top_grid.setColumnStretch(1, 1)
        top_grid.setColumnStretch(2, 2)
        top_grid.setColumnStretch(3, 2)
        top_grid.setColumnStretch(4, 0)
        top_grid.setColumnMinimumWidth(4, 250)

        # 1. Invoice Number
        self.invoice_input = QLineEdit()
        self.invoice_input.setPlaceholderText("e.g. INV-1004")
        self.invoice_input.setStyleSheet(input_style)
        f_invoice = make_field("Invoice Number *", self.invoice_input)

        # 2. Invoice Date
        self.date_input = QDateEdit()
        self.date_input.setCalendarPopup(True)
        self.date_input.setDate(QDate.currentDate())
        self.date_input.setStyleSheet(input_style)
        f_date = make_field("Invoice Date", self.date_input)

        # 3. Customer (combo + add button)
        self.customer_combo = AutoClearSearchableComboBox()
        self.customer_combo.currentTextChanged.connect(self.check_customer_match)
        self.customer_combo.currentIndexChanged.connect(self.on_customer_changed)

        self.add_customer_btn = QPushButton("+")
        self.add_customer_btn.setToolTip("Add new customer")
        self.add_customer_btn.setProperty("class", "btn-quick-add")
        self.add_customer_btn.setStyleSheet("min-height: 36px; max-height: 36px; margin: 0px; padding: 0px; font-size: 18px; font-weight: bold; border-radius: 6px;")
        self.add_customer_btn.setFixedWidth(34)
        self.add_customer_btn.setCursor(Qt.PointingHandCursor)
        self.add_customer_btn.clicked.connect(self.handle_add_customer_click)
        self.add_customer_btn.hide()

        cust_widget = QWidget()
        cust_layout = QHBoxLayout(cust_widget)
        cust_layout.setContentsMargins(0, 0, 0, 0)
        cust_layout.setSpacing(4)
        cust_layout.addWidget(self.customer_combo, 1)
        cust_layout.addWidget(self.add_customer_btn)
        f_cust = make_field("Customer", cust_widget)

        # 4. Dispatch Godown (combo + add button)
        self.godown_combo = QComboBox()
        self.godown_combo.setStyleSheet(input_style)
        self.godown_combo.setFixedHeight(36)
        self.godown_combo.currentIndexChanged.connect(self.on_godown_changed)

        self.add_godown_btn = QPushButton("+")
        self.add_godown_btn.setToolTip("Add new godown")
        self.add_godown_btn.setProperty("class", "btn-quick-add")
        self.add_godown_btn.setStyleSheet("min-height: 36px; max-height: 36px; margin: 0px; padding: 0px; font-size: 18px; font-weight: bold; border-radius: 6px;")
        self.add_godown_btn.setFixedWidth(34)
        self.add_godown_btn.setCursor(Qt.PointingHandCursor)
        self.add_godown_btn.clicked.connect(self.handle_add_godown_click)

        godown_widget = QWidget()
        godown_layout = QHBoxLayout(godown_widget)
        godown_layout.setContentsMargins(0, 0, 0, 0)
        godown_layout.setSpacing(4)
        godown_layout.addWidget(self.godown_combo, 1)
        godown_layout.addWidget(self.add_godown_btn)
        f_godown = make_field("Godown (Optional)", godown_widget)

        # 5. Tax Invoice (GST)
        self.gst_enabled_checkbox = QCheckBox("Tax Invoice (GST)")
        self.gst_enabled_checkbox.setStyleSheet("font-size: 12px; font-weight: 500;")
        self.gst_enabled_checkbox.stateChanged.connect(self.on_gst_checkbox_changed)
        self.gst_type_combo = QComboBox()
        self.gst_type_combo.addItems(["CGST+SGST", "IGST"])
        self.gst_type_combo.setStyleSheet("QComboBox { min-height: 28px; padding: 2px 8px; }")
        self.gst_type_combo.setMinimumWidth(120)
        self.gst_type_combo.view().setMinimumWidth(150)
        self.gst_type_combo.currentTextChanged.connect(self.update_summary)
        self.gst_type_combo.activated.connect(self.on_gst_type_activated)
        self.gst_enabled_label = QLabel("Tax Invoicing")
        self.gst_enabled_label.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #475569;")

        self.gst_top_container = QWidget()
        gst_top_vl = QVBoxLayout(self.gst_top_container)
        gst_top_vl.setContentsMargins(0, 0, 0, 0)
        gst_top_vl.setSpacing(3)
        gst_top_vl.addWidget(self.gst_enabled_label)
        gst_cb_wrap = QWidget()
        gst_cb_wrap_l = QHBoxLayout(gst_cb_wrap)
        gst_cb_wrap_l.setContentsMargins(0, 0, 0, 0)
        gst_cb_wrap_l.setSpacing(6)
        gst_cb_wrap_l.addWidget(self.gst_enabled_checkbox)
        gst_cb_wrap_l.addWidget(self.gst_type_combo)
        gst_top_vl.addWidget(gst_cb_wrap)

        # Row 0: Invoice Number, Date, Customer, Dispatch Godown, Tax Invoice
        top_grid.addWidget(f_invoice, 0, 0)
        top_grid.addWidget(f_date, 0, 1)
        top_grid.addWidget(f_cust, 0, 2)
        top_grid.addWidget(f_godown, 0, 3)
        top_grid.addWidget(self.gst_top_container, 0, 4)

        top_layout.addLayout(top_grid)

        # Collapsible Tally-style Dispatch & Order Details Panel
        self.dispatch_panel = QWidget()
        disp_grid = QGridLayout(self.dispatch_panel)
        disp_grid.setContentsMargins(0, 4, 0, 0)
        disp_grid.setHorizontalSpacing(10)
        disp_grid.setVerticalSpacing(6)
        compact_style = "min-height: 24px; padding: 2px 6px; font-size: 11.5px;"

        self.delivery_note_input = QLineEdit()
        self.delivery_note_input.setPlaceholderText("Delivery Note")
        self.delivery_note_input.setStyleSheet(compact_style)
        self.payment_terms_input = QLineEdit()
        self.payment_terms_input.setPlaceholderText("e.g. Cash / Credit 15 Days")
        self.payment_terms_input.setStyleSheet(compact_style)
        self.reference_no_input = QLineEdit()
        self.reference_no_input.setPlaceholderText("Reference No. & Date")
        self.reference_no_input.setStyleSheet(compact_style)
        self.other_references_input = QLineEdit()
        self.other_references_input.setPlaceholderText("Other References")
        self.other_references_input.setStyleSheet(compact_style)
        self.buyer_order_no_input = QLineEdit()
        self.buyer_order_no_input.setPlaceholderText("Buyer's Order No.")
        self.buyer_order_no_input.setStyleSheet(compact_style)
        self.buyer_order_date_input = QLineEdit()
        self.buyer_order_date_input.setPlaceholderText("Order Date")
        self.buyer_order_date_input.setStyleSheet(compact_style)

        self.dispatch_doc_no_input = QLineEdit()
        self.dispatch_doc_no_input.setPlaceholderText("Dispatch Doc No.")
        self.dispatch_doc_no_input.setStyleSheet(compact_style)
        self.delivery_note_date_input = QLineEdit()
        self.delivery_note_date_input.setPlaceholderText("Delivery Note Date")
        self.delivery_note_date_input.setStyleSheet(compact_style)
        self.dispatched_through_input = QLineEdit()
        self.dispatched_through_input.setPlaceholderText("e.g. Courier / Transport")
        self.dispatched_through_input.setStyleSheet(compact_style)
        self.destination_input = QLineEdit()
        self.destination_input.setPlaceholderText("Destination")
        self.destination_input.setStyleSheet(compact_style)
        self.place_of_supply_input = QLineEdit()
        self.place_of_supply_input.setPlaceholderText("e.g. Tamil Nadu")
        self.place_of_supply_input.setStyleSheet(compact_style)
        self.terms_of_delivery_input = QLineEdit()
        self.terms_of_delivery_input.setPlaceholderText("Terms of Delivery")
        self.terms_of_delivery_input.setStyleSheet(compact_style)

        disp_fields_row0 = [
            ("Delivery Note", self.delivery_note_input),
            ("Mode/Terms of Payment", self.payment_terms_input),
            ("Reference No. & Date", self.reference_no_input),
            ("Other References", self.other_references_input),
            ("Buyer's Order No.", self.buyer_order_no_input),
            ("Order Dated", self.buyer_order_date_input),
        ]
        disp_fields_row1 = [
            ("Dispatch Doc No.", self.dispatch_doc_no_input),
            ("Delivery Note Date", self.delivery_note_date_input),
            ("Dispatched through", self.dispatched_through_input),
            ("Destination", self.destination_input),
            ("Place of Supply", self.place_of_supply_input),
            ("Terms of Delivery", self.terms_of_delivery_input),
        ]
        for col_idx, (lbl, w) in enumerate(disp_fields_row0):
            disp_grid.addWidget(make_field(lbl, w), 0, col_idx)
        for col_idx, (lbl, w) in enumerate(disp_fields_row1):
            disp_grid.addWidget(make_field(lbl, w), 1, col_idx)
        self.dispatch_panel.setVisible(False)
        top_layout.addWidget(self.dispatch_panel)
        main_layout.addWidget(top_panel)

        # =========================================================================
        # BLOCK 2 (Middle Block): Items Entry & Table Card
        # =========================================================================
        bottom_panel = QFrame()
        bottom_panel.setProperty("class", "CardFrame")
        bottom_layout = QVBoxLayout(bottom_panel)
        bottom_layout.setContentsMargins(16, 12, 16, 14)
        bottom_layout.setSpacing(10)

        entry_title = QLabel("Add Items to Invoice")
        entry_title.setStyleSheet("font-size: 13.5px; font-weight: bold; color: #0f172a;")
        bottom_layout.addWidget(entry_title)

        # Hidden discount input
        self.discount_input = QDoubleSpinBox()
        self.discount_input.hide()

        # Item Entry Row (Clean single horizontal row)
        item_row = QHBoxLayout()
        item_row.setContentsMargins(0, 0, 0, 0)
        item_row.setSpacing(8)

        # 1. Item Name + Quick Add Button (Expanded across available space)
        self.product_combo = SearchableProductComboBox()
        self.product_combo.setPlaceholderText("Select / Search Product")
        self.product_combo.currentIndexChanged.connect(self.update_rate_on_product_change)
        self.product_combo.currentTextChanged.connect(self.check_product_match)
        if self.product_combo.lineEdit():
            self.product_combo.lineEdit().textChanged.connect(self.check_product_match)

        self.add_product_btn = QPushButton("+")
        self.add_product_btn.setToolTip("Add new product to master records")
        self.add_product_btn.setProperty("class", "btn-quick-add")
        self.add_product_btn.setStyleSheet("min-height: 36px; max-height: 36px; margin: 0px; padding: 0px; font-size: 18px; font-weight: bold; border-radius: 6px;")
        self.add_product_btn.setFixedWidth(32)
        self.add_product_btn.setCursor(Qt.PointingHandCursor)
        self.add_product_btn.clicked.connect(self.handle_add_product_click)
        self.add_product_btn.hide()

        prod_item_widget = QWidget()
        prod_item_layout = QHBoxLayout(prod_item_widget)
        prod_item_layout.setContentsMargins(0, 0, 0, 0)
        prod_item_layout.setSpacing(4)
        prod_item_layout.addWidget(self.product_combo, 1)
        prod_item_layout.addWidget(self.add_product_btn)

        f_pname = make_field("Item Name *", prod_item_widget)
        item_row.addWidget(f_pname, 1)

        # 2. Serial Number (Product Code lookup, positioned between Item Name and Quantity)
        self.product_code_input = QLineEdit()
        self.product_code_input.setPlaceholderText("Serial No.")
        self.product_code_input.setStyleSheet(input_style)
        self.product_code_input.returnPressed.connect(self.handle_product_code_entry)
        self.product_code_input._skip_enter_nav = True
        f_pcode = make_field("Serial Number", self.product_code_input, width=135)
        item_row.addWidget(f_pcode)

        # 3. Quantity
        self.qty_input = QDoubleSpinBox()
        self.qty_input.setDecimals(2)
        self.qty_input.setRange(0.01, 1000000.0)
        self.qty_input.setValue(1.0)
        self.qty_input.setStyleSheet(input_style)
        self.qty_input.valueChanged.connect(self.update_conversion_hint)
        f_pqty = make_field("Quantity", self.qty_input, width=80)
        item_row.addWidget(f_pqty)

        # 4. Unit
        self.unit_combo = QComboBox()
        self.unit_combo.setStyleSheet(input_style)
        self.unit_combo.view().setMinimumWidth(110)
        self.unit_combo.currentTextChanged.connect(self.on_unit_change)
        self.load_units()
        f_punit = make_field("Unit", self.unit_combo, width=90)
        item_row.addWidget(f_punit)

        # 5. Rate (per unit, GST Inclusive)
        self.rate_input = QDoubleSpinBox()
        self.rate_input.setRange(0.0, 9999999.0)
        self.rate_input.setValue(0.0)
        self.rate_input.setDecimals(2)
        self.rate_input.setStyleSheet(input_style)
        self.rate_label = QLabel("Rate (per unit):")
        self.rate_field_lbl = QLabel("Rate (₹)")
        self.rate_field_lbl.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #475569;")
        f_prate = QWidget()
        f_prate_vl = QVBoxLayout(f_prate)
        f_prate_vl.setContentsMargins(0, 0, 0, 0)
        f_prate_vl.setSpacing(3)
        f_prate_vl.addWidget(self.rate_field_lbl)
        f_prate_vl.addWidget(self.rate_input)
        f_prate.setFixedWidth(120)
        item_row.addWidget(f_prate)

        # 7. GST % (Container)
        self.gst_rate_combo = QComboBox()
        self.gst_rate_combo.addItems(["0%", "5%", "12%", "18%", "28%"])
        self.gst_rate_combo.setCurrentText("18%")
        self.gst_rate_combo.setStyleSheet(input_style)

        self.gst_item_container = make_field("GST %", self.gst_rate_combo, width=75)
        item_row.addWidget(self.gst_item_container)

        # 8. Add Item Button
        self.add_item_btn = QPushButton("Add Item")
        self.add_item_btn.setProperty("class", "btn-warning")
        self.add_item_btn.setStyleSheet("""
            QPushButton {
                background-color: #f59e0b;
                color: #ffffff;
                font-size: 12px;
                font-weight: bold;
                border: none;
                border-radius: 6px;
                min-height: 36px;
                max-height: 36px;
                padding: 0px 14px;
            }
            QPushButton:hover {
                background-color: #d97706;
            }
        """)
        self.add_item_btn.setCursor(Qt.PointingHandCursor)
        self.add_item_btn.clicked.connect(self.add_item_to_list)

        add_btn_w = QWidget()
        add_btn_w.setFixedWidth(85)
        add_btn_vl = QVBoxLayout(add_btn_w)
        add_btn_vl.setContentsMargins(0, 0, 0, 0)
        add_btn_vl.setSpacing(3)
        add_btn_spacer = QLabel(" ")
        add_btn_spacer.setStyleSheet("font-size: 11.5px;")
        add_btn_vl.addWidget(add_btn_spacer)
        add_btn_vl.addWidget(self.add_item_btn)
        item_row.addWidget(add_btn_w)

        bottom_layout.addLayout(item_row)

        # Unit Conversion Information Hint
        self.conversion_hint_lbl = QLabel("")
        self.conversion_hint_lbl.setStyleSheet("""
            QLabel {
                background-color: #ecfdf5;
                color: #065f46;
                border: 1px solid #a7f3d0;
                border-radius: 4px;
                padding: 5px 10px;
                font-size: 11.5px;
                font-weight: 600;
            }
        """)
        self.conversion_hint_lbl.setVisible(False)
        bottom_layout.addWidget(self.conversion_hint_lbl)

        # Items Table
        self.table = QTableWidget()
        self.setup_table_columns(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        bottom_layout.addWidget(self.table, 1)

        # Add Block 2 with vertical stretch 1 so it fills the rest of the tab
        main_layout.addWidget(bottom_panel, 1)

        # =========================================================================
        # BLOCK 3 (Bottom Block): Payment Details & Summary Card
        # =========================================================================
        payment_panel = QFrame()
        payment_panel.setProperty("class", "CardFrame")
        payment_layout = QVBoxLayout(payment_panel)
        payment_layout.setContentsMargins(16, 12, 16, 12)
        payment_layout.setSpacing(10)

        # Header Row: Title
        pay_title_lbl = QLabel("Payment Details")
        pay_title_lbl.setStyleSheet("font-size: 13.5px; font-weight: bold; color: #0f172a;")
        payment_layout.addWidget(pay_title_lbl)

        # Horizontal Row for Payment Fields
        pay_row = QHBoxLayout()
        pay_row.setContentsMargins(0, 0, 0, 0)
        pay_row.setSpacing(14)

        # 1. Payment Mode
        self.pay_mode_combo = QComboBox()
        self.pay_mode_combo.addItems(["Cash", "Bank"])
        self.pay_mode_combo.setStyleSheet(input_style)
        self.pay_mode_combo.currentTextChanged.connect(self.toggle_bank_account)
        self.pay_mode_combo.currentIndexChanged.connect(lambda: self.toggle_bank_account())
        f_mode = make_field("Payment Mode", self.pay_mode_combo, width=170)
        pay_row.addWidget(f_mode)

        # 2. Select Bank A/c
        self.bank_combo = QComboBox()
        self.bank_combo.setStyleSheet(input_style)
        self.bank_combo.setEnabled(False)
        f_bank = make_field("Select Bank A/c", self.bank_combo, width=260)
        pay_row.addWidget(f_bank)

        # 3. Paid Amount (₹)
        self.paid_input = QDoubleSpinBox()
        self.paid_input.setRange(0, 9999999)
        self.paid_input.setValue(0.0)
        self.paid_input.setDecimals(2)
        self.paid_input.setStyleSheet(input_style)
        self.paid_input.valueChanged.connect(self.update_summary)
        f_paid = make_field("Paid Amount (₹)", self.paid_input, width=170)
        pay_row.addWidget(f_paid)

        self.auto_round_off_check = QCheckBox("Auto Round Off")
        self.auto_round_off_check.setChecked(True)
        self.auto_round_off_check.setStyleSheet("font-size: 12px; font-weight: 600; color: #334155;")
        self.auto_round_off_check.stateChanged.connect(self.update_summary)
        pay_row.addWidget(self.auto_round_off_check, 0, Qt.AlignBottom)

        pay_row.addStretch()
        payment_layout.addLayout(pay_row)

        # Summary Bar (GST Breakdown, Totals, Paid, Balance, and Save Button)
        summary_bar = QHBoxLayout()
        summary_bar.setContentsMargins(0, 2, 0, 0)
        summary_bar.setSpacing(16)

        summary_left = QVBoxLayout()
        summary_left.setContentsMargins(0, 0, 0, 0)
        summary_left.setSpacing(4)

        self.gst_summary_lbl = QLabel("")
        self.gst_summary_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #334155;")
        self.gst_summary_lbl.setWordWrap(True)
        self.gst_summary_lbl.setVisible(False)
        summary_left.addWidget(self.gst_summary_lbl)

        summary_totals_row = QHBoxLayout()
        summary_totals_row.setContentsMargins(0, 0, 0, 0)
        summary_totals_row.setSpacing(14)

        self.total_lbl = QLabel("Final Invoice Total: ₹0.00")
        self.total_lbl.setStyleSheet("font-size: 13.5px; font-weight: bold; color: #4338ca;")
        self.total_lbl.setWordWrap(True)

        self.paid_summary_lbl = QLabel("Paid Amount: ₹0.00")
        self.paid_summary_lbl.setStyleSheet("font-size: 13px; font-weight: 600; color: #059669;")
        self.paid_summary_lbl.setWordWrap(True)

        self.balance_lbl = QLabel("Balance Receivable: ₹0.00")
        self.balance_lbl.setStyleSheet("font-size: 13.5px; font-weight: bold; color: #d97706;")
        self.balance_lbl.setWordWrap(True)

        summary_totals_row.addWidget(self.total_lbl)
        summary_totals_row.addWidget(self.paid_summary_lbl)
        summary_totals_row.addWidget(self.balance_lbl)
        summary_totals_row.addStretch()
        summary_left.addLayout(summary_totals_row)

        summary_bar.addLayout(summary_left, 1)

        self.save_bottom_btn = QPushButton("Save && Print Invoice")
        self.save_bottom_btn.setProperty("class", "btn-success")
        self.save_bottom_btn.setStyleSheet("min-height: 36px; padding: 0px 18px; font-weight: bold; border-radius: 6px;")
        self.save_bottom_btn.setCursor(Qt.PointingHandCursor)
        self.save_bottom_btn.clicked.connect(self.save_sales_invoice)
        summary_bar.addWidget(self.save_bottom_btn)

        self.whatsapp_btn = QPushButton("📱 WhatsApp")
        self.whatsapp_btn.setToolTip("Share invoice summary to customer on WhatsApp")
        self.whatsapp_btn.setStyleSheet("min-height: 36px; padding: 0px 12px; font-weight: bold; border-radius: 6px; background-color: #dcfce7; color: #166534; border: 1px solid #86efac;")
        self.whatsapp_btn.setCursor(Qt.PointingHandCursor)
        self.whatsapp_btn.clicked.connect(self.share_invoice_whatsapp)
        summary_bar.addWidget(self.whatsapp_btn)

        self.cancel_bottom_btn = QPushButton("Cancel Edit")
        self.cancel_bottom_btn.setProperty("class", "btn-secondary")
        self.cancel_bottom_btn.setStyleSheet("min-height: 36px; padding: 0px 14px; font-weight: bold; border-radius: 6px;")
        self.cancel_bottom_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_bottom_btn.setVisible(False)
        self.cancel_bottom_btn.clicked.connect(self.cancel_edit_mode)
        summary_bar.addWidget(self.cancel_bottom_btn)

        # Save/Cancel references
        self.save_btn = self.save_bottom_btn
        self.cancel_edit_btn = self.cancel_bottom_btn

        payment_layout.addLayout(summary_bar)
        main_layout.addWidget(payment_panel)

    def setup_history_tab(self):
        layout = QVBoxLayout(self.history_tab)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(15)

        # Search Filters Panel
        filters_frame = QFrame()
        filters_frame.setProperty("class", "CardFrame")
        filters_layout = QHBoxLayout(filters_frame)
        filters_layout.setContentsMargins(15, 12, 15, 12)
        filters_layout.setSpacing(15)

        # Search Query
        filters_layout.addWidget(QLabel("Search:"))
        self.history_search = QLineEdit()
        self.history_search.setPlaceholderText("Invoice # or Customer name...")
        self.history_search.textChanged.connect(self.load_history)
        filters_layout.addWidget(self.history_search, 2)

        # Date range
        filters_layout.addWidget(QLabel("From:"))
        self.history_from_date = QDateEdit()
        self.history_from_date.setCalendarPopup(True)
        self.history_from_date.setDate(QDate.currentDate().addMonths(-1))
        self.history_from_date.dateChanged.connect(self.load_history)
        filters_layout.addWidget(self.history_from_date)

        filters_layout.addWidget(QLabel("To:"))
        self.history_to_date = QDateEdit()
        self.history_to_date.setCalendarPopup(True)
        self.history_to_date.setDate(QDate.currentDate())
        self.history_to_date.dateChanged.connect(self.load_history)
        filters_layout.addWidget(self.history_to_date)

        # Reset button
        self.reset_filter_btn = QPushButton("Reset")
        self.reset_filter_btn.setProperty("class", "btn-secondary")
        self.reset_filter_btn.clicked.connect(self.reset_history_filters)
        filters_layout.addWidget(self.reset_filter_btn)

        layout.addWidget(filters_frame)

        # History Table
        self.history_table = QTableWidget()
        self.history_table.setColumnCount(7)
        self.history_table.setHorizontalHeaderLabels([
            "Invoice #", "Date", "Customer Name", "Total (₹)", "Paid (₹)", "Balance (₹)", "Actions"
        ])
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.history_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Fixed)
        self.history_table.setColumnWidth(6, 270)
        self.history_table.verticalHeader().setVisible(False)
        self.history_table.verticalHeader().setDefaultSectionSize(54)
        layout.addWidget(self.history_table)

        # Lazy loading state
        self.history_offset = 0
        self.has_more_history = True
        self.history_table.verticalScrollBar().valueChanged.connect(self.handle_history_scroll)

    def filter_products_by_category(self):
        self.product_combo.set_products(list(self.products_cache.values()))
        placeholder = "Select / Search Product"
        self.product_combo.setPlaceholderText(placeholder)
        if self.product_combo.lineEdit():
            self.product_combo.lineEdit().setPlaceholderText(placeholder)
        self.update_rate_on_product_change()
        if hasattr(self, 'add_product_btn'):
            self.check_product_match()

    def load_customers(self, select_customer_id=None):
        curr_id = select_customer_id if select_customer_id is not None else self.customer_combo.currentData()
        self.customer_combo.blockSignals(True)
        self.customer_combo.clear()
        self.customer_combo.addItem("-- Select Customer / Cash --", None)
        session = Session()
        try:
            customers = session.query(Customer).all()
            for c in customers:
                self.customer_combo.addItem(c.name, c.id)
        except Exception as e:
            print(f"Error loading customers: {e}")
        finally:
            session.close()

        self.customer_combo.update_completer()
        self.customer_combo.blockSignals(False)

        if curr_id is not None:
            idx = self.customer_combo.findData(curr_id)
            if idx >= 0:
                self.customer_combo.setCurrentIndex(idx)
        else:
            self.customer_combo.setCurrentIndex(0)
        if hasattr(self, 'add_customer_btn'):
            self.check_customer_match()

    def toggle_dispatch_panel(self, checked):
        self.dispatch_panel.setVisible(checked)
        self.dispatch_toggle_btn.setText("▾ Dispatch / Order Details" if checked else "▸ Dispatch / Order Details")
        if not getattr(self, 'editing_sales_id', None):
            self._save_setting('sales_dispatch_expanded', 'true' if checked else 'false')

    def on_customer_changed(self):
        cust_id = self.customer_combo.currentData()
        if not cust_id:
            return
        session = Session()
        try:
            cust = session.query(Customer).get(cust_id)
            if not cust:
                return
            c_state, c_code = get_state_from_gstin(cust.gst)
            shop_gst_row = session.query(Setting).filter_by(key='shop_gst').first()
            shop_state_row = session.query(Setting).filter_by(key='shop_state').first()
            shop_code_row = session.query(Setting).filter_by(key='shop_state_code').first()
            _, s_code = get_state_from_gstin(shop_gst_row.value if shop_gst_row else "")
            s_code = (shop_code_row.value if shop_code_row and shop_code_row.value else s_code)
            s_state = (shop_state_row.value if shop_state_row and shop_state_row.value else get_state_from_gstin(shop_gst_row.value if shop_gst_row else "")[0])

            if hasattr(self, 'place_of_supply_input') and not self.place_of_supply_input.text().strip():
                if c_state:
                    self.place_of_supply_input.setText(c_state)
                elif s_state:
                    self.place_of_supply_input.setText(s_state)

            if hasattr(self, 'gst_type_combo') and c_code and s_code:
                self.gst_type_combo.setCurrentText("IGST" if c_code != s_code else "CGST+SGST")
        finally:
            session.close()

    def check_customer_match(self):
        text = self.customer_combo.currentText().strip()
        if not text or text == "-- Select Customer / Cash --":
            self.add_customer_btn.hide()
            return
        
        matched = False
        for i in range(self.customer_combo.count()):
            item_text = self.customer_combo.itemText(i).strip()
            if item_text and item_text != "-- Select Customer / Cash --" and item_text.lower() == text.lower():
                matched = True
                if self.customer_combo.currentIndex() != i:
                    self.customer_combo.setCurrentIndex(i)
                break
        
        if not matched:
            self.add_customer_btn.show()
        else:
            self.add_customer_btn.hide()

    def handle_add_customer_click(self):
        from ui.masters.customers import CustomerDialog
        typed_text = self.customer_combo.currentText().strip()
        if typed_text == "-- Select Customer / Cash --":
            typed_text = ""
        dlg = CustomerDialog(initial_name=typed_text, parent=self)
        if dlg.exec() == QDialog.Accepted and hasattr(dlg, 'saved_customer_id'):
            self.load_customers(select_customer_id=dlg.saved_customer_id)

    def handle_add_godown_click(self):
        from ui.masters.godowns import GodownDialog
        dlg = GodownDialog(parent=self)
        if dlg.exec() == QDialog.Accepted and hasattr(dlg, 'saved_godown_id'):
            self.load_godowns(select_godown_id=dlg.saved_godown_id)

    def load_godowns(self, select_godown_id=None):
        session = Session()
        try:
            godowns = session.query(Godown).filter_by(is_active=True).order_by(Godown.name).all()
            self.godown_combo.blockSignals(True)
            self.godown_combo.clear()
            self.godown_combo.addItem("🏬 Main Shop (Default)", None)
            selected_idx = 0
            for i, g in enumerate(godowns, start=1):
                disp = f"🏢 {g.name} ({g.code})"
                self.godown_combo.addItem(disp, g.id)
                if select_godown_id and g.id == select_godown_id:
                    selected_idx = i

            self.godown_combo.setCurrentIndex(selected_idx)
            self.godown_combo.blockSignals(False)
            self.on_godown_changed()
        finally:
            session.close()

    def on_godown_changed(self):
        self.update_conversion_hint()
        self.update_product_code_completer()

    def update_product_code_completer(self):
        if not hasattr(self, 'products_cache') or not hasattr(self, 'product_code_input'):
            return
        from models import ProductSerial
        session = Session()
        try:
            sel_pid = self.product_combo.currentData() if hasattr(self, 'product_combo') else None
            sel_gid = self.godown_combo.currentData() if hasattr(self, 'godown_combo') else None
            q = session.query(ProductSerial).filter_by(status="InStock")
            if sel_pid:
                q = q.filter(ProductSerial.product_id == sel_pid)
            if sel_gid is not None:
                q = q.filter((ProductSerial.godown_id == sel_gid) | (ProductSerial.godown_id == None))
            serials = q.order_by(ProductSerial.id.desc()).limit(300).all()
            codes = []
            for ps in serials:
                p = self.products_cache.get(ps.product_id)
                if not p:
                    continue
                price_str = format_inr(p.selling_price or 0.0, symbol=True)
                codes.append(f"{ps.serial_no} | {p.name} | Sale Price: {price_str}")

            if codes:
                completer = setup_wide_completer(self.product_code_input, codes, self, min_width=520)
                completer.activated[str].connect(self.handle_product_code_entry)
            else:
                self.product_code_input.setCompleter(None)
        except Exception as e:
            print(f"Error updating sales serial completer: {e}")
        finally:
            session.close()

    def check_product_match(self):
        text = self.product_combo.currentText().strip()
        if not text or text == "Select Product" or text.startswith("--"):
            self.add_product_btn.hide()
            return
        
        matched = False
        for i in range(self.product_combo.count()):
            item_text = self.product_combo.itemText(i).strip()
            if item_text and item_text != "Select Product":
                name_part = item_text
                if " | " in item_text:
                    name_part = item_text.split(" | ")[1]
                if " (" in name_part:
                    name_part = name_part.split(" (")[0]
                
                if name_part.strip().lower() == text.lower() or item_text.lower() == text.lower():
                    matched = True
                    break
        
        if not matched:
            self.add_product_btn.show()
        else:
            self.add_product_btn.hide()

    def handle_add_product_click(self):
        from ui.masters.products import ProductDialog
        typed_text = self.product_combo.currentText().strip()
        if typed_text == "Select Product":
            typed_text = ""
        dlg = ProductDialog(initial_name=typed_text, parent=self)
        if dlg.exec() == QDialog.Accepted and hasattr(dlg, 'saved_product_id'):
            self.refresh_data()
            self.product_combo.select_product_id(dlg.saved_product_id)

    def refresh_data(self):
        session = Session()
        try:
            # 1. Load Products & Cache them first to prevent early signal errors
            self.products_cache = {}
            products = session.query(Product).all()
            for p in products:
                self.products_cache[p.id] = p

            # Update auto-completer (wide popup with stock and sale price)
            self.update_product_code_completer()

            # 2. Block combo box signals during update
            self.customer_combo.blockSignals(True)
            self.bank_combo.blockSignals(True)

            # Load Customers
            self.load_customers()

            # Load Bank Accounts
            self.bank_combo.clear()
            banks = session.query(BankAccount).all()
            for b in banks:
                self.bank_combo.addItem(f"{b.bank_name} ({b.account_name})", b.id)

            # Suggest an invoice number (if not editing)
            if not self.editing_sales_id:
                last_s = session.query(SalesMaster).order_by(SalesMaster.id.desc()).first()
                if last_s:
                    self.invoice_input.setText(f"INV-{last_s.id + 1001}")
                else:
                    self.invoice_input.setText("INV-1001")

            # 3. Unblock signals and filter/load
            self.customer_combo.blockSignals(False)
            self.bank_combo.blockSignals(False)

            # Load global GST setting and saved new-entry defaults
            self.gst_globally_enabled = False
            gst_setting = session.query(Setting).filter_by(key='enable_gst').first()
            if gst_setting and gst_setting.value == 'true':
                self.gst_globally_enabled = True

            def _get_pref(k, default=None):
                row = session.query(Setting).filter_by(key=k).first()
                return row.value if (row and row.value is not None) else default

            if not self.editing_sales_id:
                pref_gst_checked = (_get_pref('sales_gst_checked', 'false') == 'true')
                self.gst_enabled_checkbox.blockSignals(True)
                self.gst_enabled_checkbox.setChecked(pref_gst_checked)
                self.gst_enabled_checkbox.blockSignals(False)

                if hasattr(self, 'gst_type_combo'):
                    pref_gst_type = _get_pref('sales_gst_type', 'CGST+SGST')
                    if pref_gst_type in ('CGST+SGST', 'IGST'):
                        self.gst_type_combo.blockSignals(True)
                        self.gst_type_combo.setCurrentText(pref_gst_type)
                        self.gst_type_combo.blockSignals(False)

                if hasattr(self, 'tax_mode_combo'):
                    pref_mode = _get_pref('sales_tax_mode', 'inclusive')
                    if pref_mode not in ('inclusive', 'exclusive'):
                        pref_mode = 'inclusive'
                    self.tax_mode_combo.blockSignals(True)
                    tm_idx = self.tax_mode_combo.findData(pref_mode)
                    if tm_idx >= 0:
                        self.tax_mode_combo.setCurrentIndex(tm_idx)
                    self.tax_mode_combo.blockSignals(False)

                if hasattr(self, 'dispatch_toggle_btn'):
                    pref_disp = (_get_pref('sales_dispatch_expanded', 'false') == 'true')
                    self.dispatch_toggle_btn.blockSignals(True)
                    self.dispatch_toggle_btn.setChecked(pref_disp)
                    self.dispatch_toggle_btn.blockSignals(False)
                    self.dispatch_panel.setVisible(pref_disp)
                    self.dispatch_toggle_btn.setText("▾ Dispatch / Order Details" if pref_disp else "▸ Dispatch / Order Details")

            if hasattr(self, 'pdf_copies_combo'):
                pref_copies = _get_pref('sales_pdf_copies', 'both')
                if pref_copies not in ('both', 'original', 'thermal'):
                    pref_copies = 'both'
                self.pdf_copies_combo.blockSignals(True)
                pc_idx = self.pdf_copies_combo.findData(pref_copies)
                if pc_idx >= 0:
                    self.pdf_copies_combo.setCurrentIndex(pc_idx)
                self.pdf_copies_combo.blockSignals(False)
            self.apply_gst_visibility()

            self.filter_products_by_category()
            self.load_units()
            self.load_godowns()
            self.toggle_bank_account()
            
            # Load History
            self.load_history()

            if hasattr(self, 'return_entry_tab'):
                self.return_entry_tab.refresh_data()
            if hasattr(self, 'return_history_tab'):
                self.return_history_tab.load_history()

        except Exception as e:
            print(f"Error loading sales options: {e}")
        finally:
            session.close()

    def load_units(self):
        curr_text = self.unit_combo.currentText() if hasattr(self, 'unit_combo') else ""
        if hasattr(self, 'unit_combo'):
            self.unit_combo.blockSignals(True)
            self.unit_combo.clear()
            session = Session()
            try:
                from models import Unit
                units = session.query(Unit).order_by(Unit.name.asc()).all()
                for u in units:
                    self.unit_combo.addItem(u.name)
            except Exception:
                pass
            finally:
                session.close()

            if self.unit_combo.count() == 0:
                self.unit_combo.addItems(["Pcs", "Box", "Kg", "Grams", "Ltr", "Mtr", "Nos", "Pack", "Set"])

            if curr_text:
                idx = self.unit_combo.findText(curr_text)
                if idx >= 0:
                    self.unit_combo.setCurrentIndex(idx)
            self.unit_combo.blockSignals(False)

    def update_rate_on_product_change(self, preserve_serial=False):
        prod_id = self.product_combo.currentData()
        if prod_id and hasattr(self, 'products_cache') and prod_id in self.products_cache:
            prod = self.products_cache[prod_id]
            self.rate_input.setValue(prod.selling_price or 0.0)
            # Do not overwrite unit Serial Number with master Product Code
            if not preserve_serial:
                self.product_code_input.clear()
                self.update_product_code_completer()

            session = Session()
            try:
                avail_units = get_available_product_units(prod, session)
                self.unit_combo.blockSignals(True)
                self.unit_combo.clear()
                self.unit_combo.addItems(avail_units)
                self.unit_combo.setCurrentIndex(0)
                self._last_selected_unit = self.unit_combo.currentText()
                self.unit_combo.blockSignals(False)
            finally:
                session.close()

            self.update_conversion_hint()
        else:
            self.rate_input.setValue(0.0)
            self.product_code_input.clear()
            self.load_units()
            self._last_selected_unit = self.unit_combo.currentText()
            self.conversion_hint_lbl.setVisible(False)

    def on_unit_change(self, new_unit):
        prod_id = self.product_combo.currentData()
        if prod_id and hasattr(self, 'products_cache') and prod_id in self.products_cache:
            prod = self.products_cache[prod_id]
            session = Session()
            try:
                old_u = getattr(self, '_last_selected_unit', None)
                if old_u and old_u != new_unit and self.rate_input.value() > 0:
                    new_rate = convert_rate_between_units(self.rate_input.value(), old_u, new_unit, prod, session)
                    self.rate_input.setValue(new_rate)
                self._last_selected_unit = new_unit
            finally:
                session.close()
        self.update_conversion_hint()

    def update_conversion_hint(self):
        prod_id = self.product_combo.currentData()
        if not prod_id or not hasattr(self, 'products_cache') or prod_id not in self.products_cache:
            self.conversion_hint_lbl.setVisible(False)
            return

        prod = self.products_cache[prod_id]
        session = Session()
        try:
            main_u, sub_u, rate = get_product_unit_info(prod, session)
            sel_godown_id = self.godown_combo.currentData() if hasattr(self, 'godown_combo') else None
            loc_stock_qty = get_location_stock(session, sel_godown_id, prod.id)
            loc_stock_info = format_stock_display(loc_stock_qty, main_u, sub_u, rate)
            total_stock_info = format_stock_display(prod.stock_qty, main_u, sub_u, rate)
            if sel_godown_id:
                godown_name = self.godown_combo.currentText().split(" (")[0].replace("🏢 ", "")
                stock_summary = f"Available in {godown_name}: {loc_stock_info} (Total Shop Stock: {total_stock_info})"
            else:
                stock_summary = f"Available in Shop: {loc_stock_info}"

            if not sub_u or rate <= 1:
                self.conversion_hint_lbl.setText(f"📦 {stock_summary}")
                self.conversion_hint_lbl.setVisible(True)
                return

            sel_unit = self.unit_combo.currentText().strip()
            qty = self.qty_input.value()
            base_qty = calculate_base_qty(prod, qty, sel_unit, session)

            if sel_unit.lower() == main_u.lower():
                text = f"🔄 Unit Conversion: {qty:g} {main_u} = {base_qty:g} {sub_u} (Rule: 1 {main_u} = {rate:g} {sub_u}) | Stock deduction: -{base_qty:g} {sub_u} | 📦 {stock_summary}"
            else:
                main_equiv = qty / rate if rate > 0 else 0
                text = f"🔄 Unit Conversion: {qty:g} {sub_u} = {main_equiv:g} {main_u} (Rule: 1 {main_u} = {rate:g} {sub_u}) | Stock deduction: -{qty:g} {sub_u} | 📦 {stock_summary}"

            self.conversion_hint_lbl.setText(text)
            self.conversion_hint_lbl.setVisible(True)
        finally:
            session.close()

    def handle_product_code_entry(self, selected_text=None):
        if hasattr(selected_text, 'data'):
            text = str(selected_text.data() or "").strip()
        elif isinstance(selected_text, str):
            text = selected_text.strip()
        else:
            text = self.product_code_input.text().strip()
        if not text:
            self.qty_input.setFocus()
            self.qty_input.selectAll()
            return
        code = text.split(" | ")[0].strip() if " | " in text else text

        from models import ProductSerial
        found_product = None
        is_unit_serial = False
        sess_sn = Session()
        try:
            ps = sess_sn.query(ProductSerial).filter_by(serial_no=code, status="InStock").first()
            if ps and ps.product_id in self.products_cache:
                found_product = self.products_cache[ps.product_id]
                is_unit_serial = True
        finally:
            sess_sn.close()

        if found_product and is_unit_serial:
            self.product_combo.blockSignals(True)
            self.product_combo.select_product_id(found_product.id)
            self.product_combo.blockSignals(False)
            self.update_rate_on_product_change(preserve_serial=True)
            self.product_code_input.setText(code)
            QTimer.singleShot(0, lambda c=code: self.product_code_input.setText(c))
            self.qty_input.setFocus()
            self.qty_input.selectAll()
            return

        # If a product is already selected, treat typed text as unit serial number
        if self.product_combo.currentData():
            self.qty_input.setFocus()
            self.qty_input.selectAll()
            return

        for p in self.products_cache.values():
            p_code = (p.product_code or "").strip()
            p_bar = (getattr(p, "barcode", "") or "").strip()
            if p_code == code or (p_bar and p_bar == code):
                found_product = p
                break
        if found_product:
            self.product_combo.select_product_id(found_product.id)
            self.product_code_input.clear()
            self.qty_input.setFocus()
            self.qty_input.selectAll()
        else:
            QMessageBox.warning(self, "Serial Number Not Found", f"InStock Serial Number '{code}' Not Found.")
            self.product_code_input.selectAll()
            self.product_code_input.setFocus()

    def toggle_bank_account(self, mode=None):
        if mode is None:
            mode = self.pay_mode_combo.currentText()
        self.bank_combo.setEnabled(mode == "Bank")

    def _save_setting(self, key, value):
        session = Session()
        try:
            row = session.query(Setting).filter_by(key=key).first()
            if not row:
                session.add(Setting(key=key, value=value))
            else:
                row.value = value
            session.commit()
        except Exception as e:
            session.rollback()
            print(f"Error saving setting '{key}': {e}")
        finally:
            session.close()

    def current_tax_mode(self):
        if hasattr(self, 'tax_mode_combo'):
            return self.tax_mode_combo.currentData() or "inclusive"
        return "inclusive"

    def current_pdf_copies(self):
        if hasattr(self, 'pdf_copies_combo'):
            return self.pdf_copies_combo.currentData() or "both"
        return "both"

    def on_pdf_copies_changed(self):
        self._save_setting('sales_pdf_copies', self.current_pdf_copies())

    def on_tax_mode_changed(self):
        if not getattr(self, 'editing_sales_id', None):
            self._save_setting('sales_tax_mode', self.current_tax_mode())
        self.apply_gst_visibility()

    def on_gst_type_activated(self):
        if not getattr(self, 'editing_sales_id', None):
            self._save_setting('sales_gst_type', self.gst_type_combo.currentText())

    def on_gst_checkbox_changed(self):
        if not getattr(self, 'editing_sales_id', None):
            self._save_setting('sales_gst_checked', 'true' if self.gst_enabled_checkbox.isChecked() else 'false')
        self.apply_gst_visibility()

    def _is_gst_active(self):
        globally_enabled = getattr(self, 'gst_globally_enabled', False)
        is_editing_gst = bool(getattr(self, 'editing_sales_id', None) and self.gst_enabled_checkbox.isChecked())
        return (globally_enabled or is_editing_gst) and self.gst_enabled_checkbox.isChecked()

    def apply_gst_visibility(self):
        globally_enabled = getattr(self, 'gst_globally_enabled', False)
        is_editing_gst = bool(getattr(self, 'editing_sales_id', None) and self.gst_enabled_checkbox.isChecked())
        show_gst_controls = globally_enabled or is_editing_gst

        self.gst_enabled_label.setVisible(show_gst_controls)
        self.gst_enabled_checkbox.setVisible(show_gst_controls)
        if hasattr(self, 'gst_top_container'):
            self.gst_top_container.setVisible(show_gst_controls)

        gst_active = self._is_gst_active()
        tax_mode = self.current_tax_mode()
        
        if hasattr(self, 'tax_mode_label'):
            self.tax_mode_label.setVisible(gst_active)
        if hasattr(self, 'tax_mode_combo'):
            self.tax_mode_combo.setVisible(gst_active)
        if hasattr(self, 'gst_type_combo'):
            self.gst_type_combo.setVisible(gst_active)
        self.gst_rate_combo.setVisible(gst_active)
        if hasattr(self, 'gst_item_container'):
            self.gst_item_container.setVisible(gst_active)
        if hasattr(self, 'rate_field_lbl'):
            if gst_active:
                self.rate_field_lbl.setText("Rate (₹) - GST Excl." if tax_mode == "exclusive" else "Rate (₹) - GST Incl.")
            else:
                self.rate_field_lbl.setText("Rate (₹)")
        
        self.setup_table_columns(gst_active)
        self.update_table()

    def setup_table_columns(self, gst_active):
        if gst_active:
            rate_hdr = "Rate (₹)\n(GST Exclusive)" if self.current_tax_mode() == "exclusive" else "Rate (₹)\n(GST Inclusive)"
            self.table.setColumnCount(10)
            self.table.setHorizontalHeaderLabels([
                "Serial No.", "Product Name", "Quantity", "Unit",
                rate_hdr, "Taxable Value (₹)", "GST %",
                "Tax Amount (₹)", "Total (₹)", "Action"
            ])
            header = self.table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.Interactive)
            header.setSectionResizeMode(1, QHeaderView.Stretch)
            self.table.setColumnWidth(0, 80)   # Serial No.
            self.table.setColumnWidth(2, 62)   # Quantity
            self.table.setColumnWidth(3, 50)   # Unit
            self.table.setColumnWidth(4, 110)  # Rate (₹) - GST Inclusive
            self.table.setColumnWidth(5, 115)  # Taxable Value (₹)
            self.table.setColumnWidth(6, 54)   # GST %
            self.table.setColumnWidth(7, 105)  # Tax Amount (₹)
            self.table.setColumnWidth(8, 85)   # Total (₹)
            header.setSectionResizeMode(9, QHeaderView.Fixed)
            self.table.setColumnWidth(9, 95)   # Action
        else:
            self.table.setColumnCount(7)
            self.table.setHorizontalHeaderLabels([
                "Serial No.", "Product Name", "Quantity", "Unit", "Rate (₹)", "Total (₹)", "Action"
            ])
            header = self.table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.Interactive)
            header.setSectionResizeMode(1, QHeaderView.Stretch)
            self.table.setColumnWidth(0, 85)   # Serial No.
            self.table.setColumnWidth(2, 62)   # Quantity
            self.table.setColumnWidth(3, 54)   # Unit
            self.table.setColumnWidth(4, 88)   # Rate (₹)
            self.table.setColumnWidth(5, 92)   # Total (₹)
            header.setSectionResizeMode(6, QHeaderView.Fixed)
            self.table.setColumnWidth(6, 95)   # Action

    def add_item_to_list(self):
        prod_idx = self.product_combo.currentIndex()
        if prod_idx < 0:
            return

        prod_id = self.product_combo.currentData()
        qty = self.qty_input.value()
        unit = self.unit_combo.currentText()
        rate = self.rate_input.value()
        disc = self.discount_input.value() if hasattr(self, 'discount_input') else 0.0

        if qty <= 0:
            QMessageBox.warning(self, "Invalid Quantity", "Quantity must be greater than zero.")
            return
        if rate < 0:
            QMessageBox.warning(self, "Invalid Rate", "Rate cannot be negative.")
            return
        if disc < 0:
            QMessageBox.warning(self, "Invalid Discount", "Discount cannot be negative.")
            return
        if disc > (qty * rate):
            QMessageBox.warning(
                self, "Invalid Discount",
                f"Discount (₹{format_inr(disc)}) cannot exceed item total (₹{format_inr(qty * rate)})!"
            )
            return

        gst_active = self._is_gst_active()
        gst_type = self.gst_type_combo.currentText() if hasattr(self, 'gst_type_combo') else "CGST+SGST"
        tax_mode = self.current_tax_mode()
        if gst_active:
            gst_rate_text = self.gst_rate_combo.currentText().replace("%", "")
            gst_rate = float(gst_rate_text)
        else:
            gst_rate = 0.0

        calc = calculate_gst_line(rate, qty, gst_rate, gst_type, gst_active, disc, tax_mode=tax_mode)
        taxable_value = calc["taxable_value"]
        tax_amount = calc["tax_amount"]

        # Retrieve cached stock limit
        p_cache = self.products_cache.get(prod_id)
        if not p_cache:
            return

        session = Session()
        try:
            prod_db = session.query(Product).get(prod_id)
            main_u, sub_u, conv_rate = get_product_unit_info(prod_db, session)
            requested_base_qty = calculate_base_qty(prod_db, qty, unit, session)

            current_added_base_qty = 0.0
            for item in self.invoice_items:
                if item["product_id"] == prod_id:
                    current_added_base_qty += item.get("base_qty", item["qty"])

            sel_godown_id = self.godown_combo.currentData() if hasattr(self, 'godown_combo') else None
            original_allocated_base = 0.0
            if self.editing_sales_id:
                orig_sale = session.query(SalesMaster).get(self.editing_sales_id)
                if orig_sale and orig_sale.godown_id == sel_godown_id:
                    old_items = session.query(SalesItem).filter_by(sales_id=self.editing_sales_id, product_id=prod_id).all()
                    for old_item in old_items:
                        original_allocated_base += (old_item.base_qty if old_item.base_qty is not None else old_item.qty)

            loc_stock = get_location_stock(session, sel_godown_id, prod_id)
            effective_stock = loc_stock + original_allocated_base
            if (current_added_base_qty + requested_base_qty) > effective_stock:
                avail_disp = format_stock_display(effective_stock, main_u, sub_u, conv_rate)
                req_disp = format_stock_display(current_added_base_qty + requested_base_qty, main_u, sub_u, conv_rate)
                loc_name = "Main Shop" if not sel_godown_id else self.godown_combo.currentText().split(" (")[0].replace("🏢 ", "")
                QMessageBox.warning(
                    self, 
                    "Stock Alert", 
                    f"Insufficient stock for {p_cache.name} in '{loc_name}'!\nAvailable: {avail_disp}\nRequested: {req_disp}"
                )
                return
        finally:
            session.close()

        entered_sn = self.product_code_input.text().strip()
        serial_no = entered_sn if (entered_sn and entered_sn != "-") else ""
        hsn_code = getattr(p_cache, 'hsn_code', '') or ""

        # Check if already added (match by product_id AND unit AND gst_rate AND serial_no)
        for item in self.invoice_items:
            if (item["product_id"] == prod_id and item.get("unit") == unit
                    and item.get("gst_rate", 0.0) == gst_rate and item.get("serial_no", "") == serial_no):
                combined_qty = item["qty"] + qty
                combined_disc = item.get("discount", 0.0) + disc
                if combined_disc > (combined_qty * rate):
                    QMessageBox.warning(
                        self, "Invalid Discount",
                        f"Combined discount (₹{format_inr(combined_disc)}) cannot exceed item total (₹{format_inr(combined_qty * rate)})!"
                    )
                    return
                item["qty"] = combined_qty
                item["base_qty"] = item.get("base_qty", 0.0) + requested_base_qty
                item["rate"] = rate  
                item["discount"] = combined_disc
                item["hsn_code"] = hsn_code
                combined_calc = calculate_gst_line(rate, combined_qty, gst_rate, gst_type, gst_active, combined_disc, tax_mode=tax_mode)
                item["taxable_value"] = combined_calc["taxable_value"]
                item["tax_amount"] = combined_calc["tax_amount"]
                self.update_table()
                self.reset_item_inputs()
                return

        self.invoice_items.append({
            "product_id": prod_id,
            "product_code": p_cache.product_code if p_cache.product_code else "-",
            "serial_no": serial_no,
            "hsn_code": hsn_code,
            "name": p_cache.name,
            "qty": qty,
            "base_qty": requested_base_qty,
            "unit": unit,
            "rate": rate,
            "discount": disc,
            "gst_rate": gst_rate,
            "tax_amount": tax_amount,
            "taxable_value": taxable_value
        })
        
        self.update_table()
        self.reset_item_inputs()

    def reset_item_inputs(self):
        self.product_code_input.clear()
        self.product_combo.blockSignals(True)
        self.product_combo.setCurrentIndex(-1)
        if self.product_combo.lineEdit():
            self.product_combo.lineEdit().clear()
        self.product_combo.blockSignals(False)
        self.qty_input.setValue(1)
        self.rate_input.setValue(0.0)
        if hasattr(self, 'discount_input'):
            self.discount_input.setValue(0.0)
        if hasattr(self, 'add_product_btn'):
            self.add_product_btn.hide()
        QTimer.singleShot(0, self._focus_product_code)

    def _focus_product_code(self):
        self.product_code_input.setFocus()
        self.product_code_input.selectAll()

    def delete_item(self, row_idx):
        self.invoice_items.pop(row_idx)
        self.update_table()

    def update_table(self):
        gst_active = self._is_gst_active()
        gst_type = self.gst_type_combo.currentText() if hasattr(self, 'gst_type_combo') else "CGST+SGST"
        tax_mode = self.current_tax_mode()
        self.table.setRowCount(len(self.invoice_items))
        for i, item in enumerate(self.invoice_items):
            self.table.setItem(i, 0, QTableWidgetItem(item.get("serial_no") or item.get("product_code", "-")))
            self.table.setItem(i, 1, QTableWidgetItem(item["name"]))
            self.table.setItem(i, 2, QTableWidgetItem(f"{item['qty']:g}"))
            self.table.setItem(i, 3, QTableWidgetItem(item.get("unit", "Pcs")))
            self.table.setItem(i, 4, QTableWidgetItem(f"{item['rate']:.2f}"))

            gst_rate = item.get("gst_rate", 0.0) if gst_active else 0.0
            calc = calculate_gst_line(
                rate=item["rate"],
                qty=item["qty"],
                gst_rate=gst_rate,
                gst_type=gst_type,
                gst_enabled=gst_active,
                discount=item.get("discount", 0.0),
                tax_mode=tax_mode,
            )

            # Delete button helper
            btn_container = QWidget()
            btn_layout = QHBoxLayout(btn_container)
            btn_layout.setContentsMargins(4, 4, 4, 4)
            btn_layout.setSpacing(0)
            btn_layout.setAlignment(Qt.AlignCenter)

            del_btn = QPushButton("Delete")
            del_btn.setProperty("class", "btn-action-delete")
            del_btn.clicked.connect(lambda checked, idx=i: self.delete_item(idx))
            btn_layout.addWidget(del_btn)

            if gst_active:
                self.table.setItem(i, 5, QTableWidgetItem(f"{calc['taxable_value']:.2f}"))
                self.table.setItem(i, 6, QTableWidgetItem(f"{gst_rate:g}%"))
                self.table.setItem(i, 7, QTableWidgetItem(f"{calc['tax_amount']:.2f}"))
                self.table.setItem(i, 8, QTableWidgetItem(f"{calc['total']:.2f}"))
                self.table.setCellWidget(i, 9, btn_container)
            else:
                self.table.setItem(i, 5, QTableWidgetItem(f"{calc['total']:.2f}"))
                self.table.setCellWidget(i, 6, btn_container)

        self.update_summary()

    def _compute_totals(self):
        gst_active = self._is_gst_active()
        gst_type = self.gst_type_combo.currentText() if hasattr(self, 'gst_type_combo') else "CGST+SGST"
        tax_mode = self.current_tax_mode()
        taxable_amount = 0.0
        total_cgst = 0.0
        total_sgst = 0.0
        total_igst = 0.0
        total_gst = 0.0
        raw_total = 0.0

        for item in self.invoice_items:
            calc = calculate_gst_line(
                rate=item["rate"],
                qty=item["qty"],
                gst_rate=item.get("gst_rate", 0.0),
                gst_type=gst_type,
                gst_enabled=gst_active,
                discount=item.get("discount", 0.0),
                tax_mode=tax_mode,
            )
            taxable_amount += calc["taxable_value"]
            total_cgst += calc["cgst_amount"]
            total_sgst += calc["sgst_amount"]
            total_igst += calc["igst_amount"]
            total_gst += calc["tax_amount"]
            raw_total += calc["total"]

        taxable_amount = round(taxable_amount, 2)
        total_cgst = round(total_cgst, 2)
        total_sgst = round(total_sgst, 2)
        total_igst = round(total_igst, 2)
        total_gst = round(total_gst, 2)
        raw_total = round(raw_total, 2)

        apply_ro = bool(hasattr(self, 'auto_round_off_check') and self.auto_round_off_check.isChecked())
        round_off, total = round_invoice_total(raw_total, apply_round_off=apply_ro)
        return gst_active, gst_type, taxable_amount, total_cgst, total_sgst, total_igst, total_gst, round_off, total

    def update_summary(self):
        gst_active, gst_type, taxable_sum, cgst_sum, sgst_sum, igst_sum, tax_sum, round_off, total = self._compute_totals()
        ro_disp = f"{round_off:+.2f}" if abs(round_off) > 0.001 else "0.00"
        if hasattr(self, 'gst_summary_lbl'):
            if gst_active:
                if gst_type == "IGST":
                    self.gst_summary_lbl.setText(
                        f"Taxable Amount: ₹{format_inr(taxable_sum)} | IGST: ₹{format_inr(igst_sum)} | "
                        f"Total GST: ₹{format_inr(tax_sum)} | Round Off: ₹{ro_disp}"
                    )
                else:
                    self.gst_summary_lbl.setText(
                        f"Taxable Amount: ₹{format_inr(taxable_sum)} | CGST: ₹{format_inr(cgst_sum)} | "
                        f"SGST: ₹{format_inr(sgst_sum)} | Total GST: ₹{format_inr(tax_sum)} | Round Off: ₹{ro_disp}"
                    )
                self.gst_summary_lbl.setVisible(True)
            elif abs(round_off) > 0.001:
                self.gst_summary_lbl.setText(f"Round Off: ₹{ro_disp}")
                self.gst_summary_lbl.setVisible(True)
            else:
                self.gst_summary_lbl.setVisible(False)

        self.total_lbl.setText(f"Final Invoice Total: ₹{format_inr(total)}")
        paid = self.paid_input.value()
        if hasattr(self, 'paid_summary_lbl'):
            self.paid_summary_lbl.setText(f"Paid Amount: ₹{format_inr(paid)}")
        balance = max(0.0, round(total - paid, 2))
        self.balance_lbl.setText(f"Balance Receivable: ₹{format_inr(balance)}")

    def _dispatch_field_map(self):
        return [
            ("delivery_note", self.delivery_note_input),
            ("payment_terms", self.payment_terms_input),
            ("reference_no", self.reference_no_input),
            ("other_references", self.other_references_input),
            ("buyer_order_no", self.buyer_order_no_input),
            ("buyer_order_date", self.buyer_order_date_input),
            ("dispatch_doc_no", self.dispatch_doc_no_input),
            ("delivery_note_date", self.delivery_note_date_input),
            ("dispatched_through", self.dispatched_through_input),
            ("destination", self.destination_input),
            ("place_of_supply", self.place_of_supply_input),
            ("terms_of_delivery", self.terms_of_delivery_input),
        ]

    def _reset_dispatch_fields(self):
        for _, w in self._dispatch_field_map():
            w.clear()

    def _build_invoice_pdf_data(self, session, sale, pdf_items, customer):
        def get_set(k, default=""):
            row = session.query(Setting).filter_by(key=k).first()
            return row.value if row and row.value is not None else default

        s_name = get_set('shop_name')
        s_contact = get_set('shop_contact')
        s_address = get_set('shop_address')
        s_gst = get_set('shop_gst')
        s_logo = get_set('shop_logo')
        s_logo_val = s_logo if s_logo and os.path.exists(s_logo) else None

        auto_s_state, auto_s_code = get_state_from_gstin(s_gst)
        s_state = get_set('shop_state') or auto_s_state
        s_state_code = get_set('shop_state_code') or auto_s_code

        c_gst = customer.gst if customer else ""
        auto_c_state, auto_c_code = get_state_from_gstin(c_gst)
        c_state = auto_c_state or s_state
        c_state_code = auto_c_code or s_state_code

        # Bank details from settings, falling back to invoice bank or first configured BankAccount
        b_holder = get_set('shop_bank_holder')
        b_name = get_set('shop_bank_name')
        b_acc = get_set('shop_bank_account')
        b_ifsc = get_set('shop_bank_ifsc')
        if not b_name and not b_acc:
            bank_tx = session.query(BankTransaction).filter_by(source_type='sale', source_id=sale.id).first()
            bank_obj = session.query(BankAccount).get(bank_tx.account_id) if bank_tx else session.query(BankAccount).first()
            if bank_obj:
                b_holder = b_holder or s_name
                b_name = bank_obj.bank_name or ""
                b_acc = bank_obj.account_number or ""

        gst_active = bool(getattr(sale, 'gst_enabled', False))
        return {
            "shop_logo": s_logo_val,
            "shop_name": s_name,
            "shop_contact": s_contact,
            "shop_address": s_address,
            "shop_gst": s_gst,
            "shop_email": get_set('shop_email'),
            "shop_state": s_state,
            "shop_state_code": s_state_code,
            "shop_tagline": get_set('shop_tagline'),
            "shop_jurisdiction": get_set('shop_jurisdiction'),
            "invoice_warranty_note": get_set('invoice_warranty_note', 'WARRANTY HAS TO BE CLAIMED FROM MANUFACTURER ONLY'),
            "shop_declaration": get_set('shop_declaration'),
            "bank_holder": b_holder,
            "bank_name": b_name,
            "bank_account": b_acc,
            "bank_ifsc": b_ifsc,
            "invoice_number": sale.invoice_number,
            "date": sale.date.strftime("%d-%b-%y") if sale.date else "",
            "raw_date": sale.date.strftime("%Y-%m-%d") if sale.date else "",
            "delivery_note": getattr(sale, 'delivery_note', '') or '',
            "payment_terms": getattr(sale, 'payment_terms', '') or '',
            "reference_no": getattr(sale, 'reference_no', '') or '',
            "other_references": getattr(sale, 'other_references', '') or '',
            "buyer_order_no": getattr(sale, 'buyer_order_no', '') or '',
            "buyer_order_date": getattr(sale, 'buyer_order_date', '') or '',
            "dispatch_doc_no": getattr(sale, 'dispatch_doc_no', '') or '',
            "delivery_note_date": getattr(sale, 'delivery_note_date', '') or '',
            "dispatched_through": getattr(sale, 'dispatched_through', '') or '',
            "destination": getattr(sale, 'destination', '') or '',
            "terms_of_delivery": getattr(sale, 'terms_of_delivery', '') or '',
            "place_of_supply": getattr(sale, 'place_of_supply', '') or c_state or s_state,
            "customer_name": customer.name if customer else "",
            "customer_mobile": customer.mobile if customer else "",
            "customer_address": customer.address if customer else "",
            "customer_gst": c_gst,
            "customer_state": c_state,
            "customer_state_code": c_state_code,
            "items": pdf_items,
            "total_amount": sale.total_amount,
            "paid_amount": sale.paid_amount,
            "balance": sale.balance_receivable,
            "round_off": float(getattr(sale, 'round_off', 0.0) or 0.0),
            "gst_enabled": gst_active,
            "gst_type": getattr(sale, 'gst_type', 'CGST+SGST') or 'CGST+SGST',
            "taxable_amount": float(getattr(sale, 'taxable_amount', sale.total_amount) or 0.0),
            "total_cgst": float(getattr(sale, 'total_cgst', 0.0) or 0.0),
            "total_sgst": float(getattr(sale, 'total_sgst', 0.0) or 0.0),
            "total_igst": float(getattr(sale, 'total_igst', 0.0) or 0.0),
            "total_gst": float(getattr(sale, 'total_gst', 0.0) or 0.0),
            "pdf_copies": self.current_pdf_copies(),
        }

    def save_sales_invoice(self):
        invoice_no = self.invoice_input.text().strip()
        cust_id = self.customer_combo.currentData()
        
        if not invoice_no:
            QMessageBox.warning(self, "Validation Error", "Please enter Invoice Number.")
            return
        if not self.invoice_items:
            QMessageBox.warning(self, "Validation Error", "Please add at least one product to the invoice.")
            return

        gst_active, gst_type, taxable_amount, total_cgst, total_sgst, total_igst, total_gst, round_off, total = self._compute_totals()
        tax_mode = self.current_tax_mode()

        paid = self.paid_input.value()
        if paid > total + 0.001:
            QMessageBox.warning(
                self, "Invalid Payment",
                f"Paid amount (₹{format_inr(paid)}) cannot exceed total invoice amount (₹{format_inr(total)})!"
            )
            return
        balance = total - paid
        if balance < 0:
            balance = 0.0

        date_q = self.date_input.date()
        bill_date = datetime.date(date_q.year(), date_q.month(), date_q.day())
        from database import validate_period_open
        ok_p, msg_p = validate_period_open(bill_date)
        if not ok_p:
            QMessageBox.warning(self, "Period Locked", msg_p)
            return

        pay_mode = self.pay_mode_combo.currentText()
        bank_id = self.bank_combo.currentData() if pay_mode == "Bank" else None

        session = Session()
        try:
            if not cust_id:
                # Find or create default customer "Mr/Mss customer"
                default_cust = session.query(Customer).filter_by(name="Mr/Mss customer").first()
                if not default_cust:
                    default_cust = Customer(name="Mr/Mss customer", mobile="N/A", address="N/A")
                    session.add(default_cust)
                    session.flush()
                cust_id = default_cust.id

            # Customer Credit Limit & Overdue Terms Control
            cust_obj = session.query(Customer).get(cust_id)
            if cust_obj and balance > 0:
                c_days = int(getattr(cust_obj, "credit_days", 0) or 0)
                if c_days > 0:
                    cutoff_dt = bill_date - datetime.timedelta(days=c_days)
                    overdue_inv = session.query(SalesMaster).filter(
                        SalesMaster.customer_id == cust_id,
                        SalesMaster.balance_receivable > 0.01,
                        SalesMaster.date < cutoff_dt,
                    ).first()
                    if overdue_inv:
                        ans_od = QMessageBox.question(
                            self,
                            "Overdue Credit Terms",
                            f"Customer '{cust_obj.name}' has an overdue invoice '{overdue_inv.invoice_number}' "
                            f"from {overdue_inv.date} (terms: {c_days} days, due ₹{format_inr(overdue_inv.balance_receivable)}).\n\n"
                            "Allow credit sale anyway?",
                            QMessageBox.Yes | QMessageBox.No,
                            QMessageBox.No,
                        )
                        if ans_od != QMessageBox.Yes:
                            session.close()
                            return

                c_limit = float(getattr(cust_obj, "credit_limit", 0.0) or 0.0)
                if c_limit > 0:
                    prev_bal = 0.0
                    if self.editing_sales_id:
                        old_s = session.query(SalesMaster).get(self.editing_sales_id)
                        if old_s and old_s.customer_id == cust_id:
                            prev_bal = float(old_s.balance_receivable or 0.0)
                    projected_due = float(cust_obj.outstanding_balance or 0.0) - prev_bal + float(balance)
                    if projected_due > c_limit + 0.01:
                        ans = QMessageBox.question(
                            self,
                            "Credit Limit Exceeded",
                            f"Customer '{cust_obj.name}' has a Credit Limit of ₹{format_inr(c_limit)}.\n"
                            f"Projected Outstanding Receivable: ₹{format_inr(projected_due)}.\n\n"
                            "Do you want to override and save anyway?",
                            QMessageBox.Yes | QMessageBox.No,
                            QMessageBox.No,
                        )
                        if ans != QMessageBox.Yes:
                            session.close()
                            return

            dispatch_godown_id = self.godown_combo.currentData()
            pay_mode = self.pay_mode_combo.currentText()
            bank_id = self.bank_combo.currentData() if pay_mode == "Bank" else None
            if pay_mode == "Bank" and paid > 0:
                if not bank_id or not session.query(BankAccount).get(bank_id):
                    QMessageBox.warning(self, "Bank Required", "Please select a valid Bank Account.")
                    session.close()
                    return

            if self.editing_sales_id:
                # 1. Fetch existing invoice
                sale = session.query(SalesMaster).get(self.editing_sales_id)
                if not sale:
                    QMessageBox.warning(self, "Error", "Invoice to update was not found.")
                    session.close()
                    return
                from models import SalesReturnMaster, Payment
                linked_ret = session.query(SalesReturnMaster).filter_by(sales_id=sale.id).first()
                if linked_ret:
                    QMessageBox.warning(self, "Cannot Edit", f"Cannot edit invoice '{sale.invoice_number}' because Credit Note '{linked_ret.return_number}' references it.")
                    session.close()
                    return
                installment_paid = sum(float(p.amount or 0.0) for p in session.query(Payment).filter_by(sales_id=sale.id).all())
                if paid + installment_paid > total + 0.001:
                    QMessageBox.warning(self, "Invalid Payment", f"Paid (₹{format_inr(paid)}) + collected installments (₹{format_inr(installment_paid)}) exceed invoice total (₹{format_inr(total)})!")
                    session.close()
                    return
                balance = max(0.0, round(total - paid - installment_paid, 2))

                # 2. Revert Old Stock
                for item in sale.items:
                    prod = session.query(Product).get(item.product_id)
                    if prod:
                        old_base = item.base_qty if item.base_qty is not None else item.qty
                        prod.stock_qty += old_base
                        if sale.godown_id:
                            adjust_godown_stock(session, sale.godown_id, item.product_id, +old_base)

                # 3. Revert Old Customer Balance
                old_customer = session.query(Customer).get(sale.customer_id)
                if old_customer:
                    old_customer.outstanding_balance -= sale.balance_receivable

                # 4. Revert Old Ledger Payments
                cash_txs = session.query(CashTransaction).filter_by(source_type='sale', source_id=sale.id).all()
                for tx in cash_txs:
                    session.delete(tx)

                bank_txs = session.query(BankTransaction).filter_by(source_type='sale', source_id=sale.id).all()
                for tx in bank_txs:
                    bank = session.query(BankAccount).get(tx.account_id)
                    if bank:
                        bank.balance -= tx.amount
                    session.delete(tx)

                # 5. Clear old sales items (they will be recreated)
                from models import ProductSerial
                for ps in session.query(ProductSerial).filter_by(sales_id=sale.id).all():
                    ps.status = "InStock"
                    ps.sales_id = None
                sale.items.clear()

                # 6. Check stock level availability for new quantities
                req_qty_by_prod = {}
                for item in self.invoice_items:
                    new_base = item.get("base_qty")
                    if new_base is None:
                        prod_tmp = session.query(Product).get(item["product_id"])
                        new_base = calculate_base_qty(prod_tmp, item["qty"], item.get("unit"), session)
                    req_qty_by_prod[item["product_id"]] = req_qty_by_prod.get(item["product_id"], 0) + new_base

                for p_id, req_q in req_qty_by_prod.items():
                    prod = session.query(Product).get(p_id)
                    loc_stock = get_location_stock(session, dispatch_godown_id, p_id)
                    if loc_stock < req_q:
                        main_u, sub_u, conv_rate = get_product_unit_info(prod, session)
                        avail_disp = format_stock_display(loc_stock, main_u, sub_u, conv_rate)
                        req_disp = format_stock_display(req_q, main_u, sub_u, conv_rate)
                        loc_name = "Main Shop" if not dispatch_godown_id else self.godown_combo.currentText().split(" (")[0].replace("🏢 ", "")
                        QMessageBox.warning(self, "Stock Level Error", f"Product '{prod.name}' ran out of stock in '{loc_name}'!\nAvailable: {avail_disp}, Requested: {req_disp}")
                        session.rollback()
                        session.close()
                        return

                # 7. Update SalesMaster Details
                sale.date = bill_date
                sale.customer_id = cust_id
                sale.godown_id = dispatch_godown_id
                sale.total_amount = total
                sale.paid_amount = paid
                sale.balance_receivable = balance
                sale.gst_enabled = gst_active
                sale.gst_type = gst_type
                sale.tax_mode = tax_mode
                sale.taxable_amount = taxable_amount
                sale.total_cgst = total_cgst
                sale.total_sgst = total_sgst
                sale.total_igst = total_igst
                sale.total_gst = total_gst
                sale.round_off = round_off
                for attr, widget in self._dispatch_field_map():
                    setattr(sale, attr, widget.text().strip() or None)

            else:
                # Check duplicate invoice number
                existing = session.query(SalesMaster).filter_by(invoice_number=invoice_no).first()
                if existing:
                    QMessageBox.warning(self, "Duplicate Invoice", f"Invoice number {invoice_no} already exists.")
                    session.close()
                    return

                # Check stock quantities for final validation
                req_qty_by_prod = {}
                for item in self.invoice_items:
                    new_base = item.get("base_qty")
                    if new_base is None:
                        prod_tmp = session.query(Product).get(item["product_id"])
                        new_base = calculate_base_qty(prod_tmp, item["qty"], item.get("unit"), session)
                    req_qty_by_prod[item["product_id"]] = req_qty_by_prod.get(item["product_id"], 0) + new_base

                for p_id, req_q in req_qty_by_prod.items():
                    prod = session.query(Product).get(p_id)
                    loc_stock = get_location_stock(session, dispatch_godown_id, p_id)
                    if loc_stock < req_q:
                        main_u, sub_u, conv_rate = get_product_unit_info(prod, session)
                        avail_disp = format_stock_display(loc_stock, main_u, sub_u, conv_rate)
                        req_disp = format_stock_display(req_q, main_u, sub_u, conv_rate)
                        loc_name = "Main Shop" if not dispatch_godown_id else self.godown_combo.currentText().split(" (")[0].replace("🏢 ", "")
                        QMessageBox.warning(self, "Stock Level Error", f"Product '{prod.name}' ran out of stock in '{loc_name}'!\nAvailable: {avail_disp}, Requested: {req_disp}")
                        session.close()
                        return

                # Save Sales Master
                dispatch_kwargs = {attr: (w.text().strip() or None) for attr, w in self._dispatch_field_map()}
                sale = SalesMaster(
                    invoice_number=invoice_no,
                    date=bill_date,
                    customer_id=cust_id,
                    godown_id=dispatch_godown_id,
                    total_amount=total,
                    paid_amount=paid,
                    balance_receivable=balance,
                    gst_enabled=gst_active,
                    gst_type=gst_type,
                    tax_mode=tax_mode,
                    taxable_amount=taxable_amount,
                    total_cgst=total_cgst,
                    total_sgst=total_sgst,
                    total_igst=total_igst,
                    total_gst=total_gst,
                    round_off=round_off,
                    **dispatch_kwargs
                )
                session.add(sale)
                session.flush()  # Populates sale.id safely within the transaction

            # Save Sales Items & deduct stock
            pdf_items = []
            for item in self.invoice_items:
                g_rate = item.get("gst_rate", 0.0) if gst_active else 0.0
                calc = calculate_gst_line(
                    rate=item["rate"],
                    qty=item["qty"],
                    gst_rate=g_rate,
                    gst_type=gst_type,
                    gst_enabled=gst_active,
                    discount=item.get("discount", 0.0),
                    tax_mode=tax_mode,
                )
                taxable_val = calc["taxable_value"]
                tax_amt = calc["tax_amount"]
                cgst_amt = calc["cgst_amount"]
                sgst_amt = calc["sgst_amount"]
                igst_amt = calc["igst_amount"]

                prod = session.query(Product).get(item["product_id"])
                item_base_qty = item.get("base_qty")
                if item_base_qty is None:
                    item_base_qty = calculate_base_qty(prod, item["qty"], item.get("unit"), session)

                hsn_val = item.get("hsn_code") or (getattr(prod, 'hsn_code', None) if prod else None) or ""
                sn_val = item.get("serial_no", "")

                s_item = SalesItem(
                    sales_id=sale.id,
                    product_id=item["product_id"],
                    qty=item["qty"],
                    base_qty=item_base_qty,
                    rate=item["rate"],
                    discount=item["discount"],
                    unit=item.get("unit", "Pcs"),
                    hsn_code=hsn_val or None,
                    serial_no=sn_val or None,
                    gst_rate=g_rate,
                    cgst_amount=cgst_amt,
                    sgst_amount=sgst_amt,
                    igst_amount=igst_amt,
                    tax_amount=tax_amt,
                    taxable_value=taxable_val
                )
                session.add(s_item)

                if sn_val:
                    from models import ProductSerial
                    for raw_sn in [s.strip() for s in str(sn_val).replace(";", ",").split(",") if s.strip()]:
                        ps = session.query(ProductSerial).filter_by(product_id=item["product_id"], serial_no=raw_sn).first()
                        if ps:
                            if ps.status in ("Sold", "Defective"):
                                QMessageBox.warning(self, "Serial Already Used", f"Serial '{raw_sn}' has status '{ps.status}' and cannot be sold.")
                                session.rollback()
                                session.close()
                                return
                            ps.status = "Sold"
                            ps.sales_id = sale.id

                if prod:
                    prod.stock_qty -= item_base_qty
                    if dispatch_godown_id:
                        adjust_godown_stock(session, dispatch_godown_id, prod.id, -item_base_qty)
                    bm = getattr(prod, 'brand_model', None) or getattr(prod, 'brand', '') or ''
                    p_name = f"{prod.name} ({bm})" if bm and bm.lower() not in prod.name.lower() else prod.name
                else:
                    p_name = f"Unknown Product (ID: {item['product_id']})"

                unit_name = item.get('unit', 'Pcs') or 'Pcs'
                pdf_items.append({
                    "name": p_name,
                    "serial_no": sn_val,
                    "hsn_code": hsn_val,
                    "qty_num": item["qty"],
                    "unit": unit_name,
                    "qty": f"{item['qty']:g} {unit_name}",
                    "rate": calc["rate_excl"],
                    "rate_incl_tax": calc["rate_incl"],
                    "discount": item["discount"],
                    "gst_rate": g_rate,
                    "cgst_amount": cgst_amt,
                    "sgst_amount": sgst_amt,
                    "igst_amount": igst_amt,
                    "tax_amount": tax_amt,
                    "taxable_value": taxable_val,
                    "total": calc["total"]
                })

            # Update Customer Outstanding Balance
            customer = session.query(Customer).get(cust_id)
            customer.outstanding_balance += balance

            # Ledger Book logging
            if paid > 0:
                desc = f"Payment for sales invoice {invoice_no}"
                if pay_mode == "Cash":
                    tx_cash = CashTransaction(
                        date=bill_date,
                        transaction_type='in',
                        amount=paid,
                        source_type='sale',
                        source_id=sale.id,
                        description=desc
                    )
                    session.add(tx_cash)
                else:
                    tx_bank = BankTransaction(
                        date=bill_date,
                        transaction_type='deposit',
                        account_id=bank_id,
                        amount=paid,
                        source_type='sale',
                        source_id=sale.id,
                        description=desc
                    )
                    session.add(tx_bank)
                    
                    # Add to bank account balance
                    bank = session.query(BankAccount).get(bank_id)
                    bank.balance += paid

            from database import get_company_invoices_dir, record_audit_log
            from utils.accounting import post_sale_voucher
            post_sale_voucher(session, sale, pay_mode=pay_mode)
            record_audit_log(
                session,
                action="UPDATE_SALE" if self.editing_sales_id else "CREATE_SALE",
                entity_type="SalesMaster",
                entity_id=sale.id,
                summary=f"Sales Invoice {sale.invoice_number}: Total=₹{total:.2f}, Paid=₹{paid:.2f}",
            )

            session.commit()

            pdf_data = self._build_invoice_pdf_data(session, sale, pdf_items, customer)

            # Prompt user to save PDF
            inv_dir = get_company_invoices_dir()
            default_path = os.path.abspath(os.path.join(inv_dir, f"{invoice_no}.pdf"))
            
            # Generate PDF
            self._generate_sale_pdf_by_mode(pdf_data, default_path)
            
            # Inform user
            QMessageBox.information(
                self, 
                "Success", 
                f"Sales invoice saved successfully!\nPDF Invoice generated at:\n{default_path}"
            )

            # Auto-open PDF on Windows
            try:
                os.startfile(default_path)
            except Exception as e:
                print(f"Could not auto-open PDF: {e}")

            # Reset page states
            self.editing_sales_id = None
            self.save_btn.setText("Save && Print Invoice")
            self.save_btn.setProperty("class", "btn-success")
            self.save_btn.style().unpolish(self.save_btn)
            self.save_btn.style().polish(self.save_btn)
            self.cancel_edit_btn.setVisible(False)
            if hasattr(self, 'save_bottom_btn'):
                self.save_bottom_btn.setText("Save && Print Invoice")
                self.save_bottom_btn.setProperty("class", "btn-success")
                self.save_bottom_btn.style().unpolish(self.save_bottom_btn)
                self.save_bottom_btn.style().polish(self.save_bottom_btn)
            if hasattr(self, 'cancel_bottom_btn'):
                self.cancel_bottom_btn.setVisible(False)
            self.invoice_input.setEnabled(True)

            self.invoice_items.clear()
            self.update_table()
            self.invoice_input.clear()
            self.pay_mode_combo.setCurrentText("Cash")
            self.toggle_bank_account("Cash")
            self.paid_input.setValue(0.0)
            self.qty_input.setValue(1)
            self.discount_input.setValue(0.0)
            self._reset_dispatch_fields()
            self.refresh_data()

        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to save invoice: {e}")
        finally:
            session.close()

    def reset_history_filters(self):
        self.history_search.clear()
        self.history_from_date.setDate(QDate.currentDate().addMonths(-1))
        self.history_to_date.setDate(QDate.currentDate())
        self.load_history()

    def handle_history_scroll(self, value):
        scrollbar = self.history_table.verticalScrollBar()
        if value == scrollbar.maximum() and scrollbar.maximum() > 0:
            if self.has_more_history:
                self.history_offset += 25
                self.load_history(reset=False)

    def load_history(self, reset=True):
        if not isinstance(reset, bool):
            reset = True
            
        if reset:
            self.history_offset = 0
            self.has_more_history = True
            self.history_table.setRowCount(0)

        session = Session()
        try:
            query = session.query(SalesMaster)
            
            # Apply date filters
            from_d = self.history_from_date.date()
            to_d = self.history_to_date.date()
            from_date = datetime.date(from_d.year(), from_d.month(), from_d.day())
            to_date = datetime.date(to_d.year(), to_d.month(), to_d.day())
            query = query.filter(SalesMaster.date >= from_date, SalesMaster.date <= to_date)
            
            # Apply search text filter
            search_text = self.history_search.text().strip()
            if search_text:
                # Join with Customer table to search by customer name
                query = query.join(Customer).filter(
                    (SalesMaster.invoice_number.ilike(f"%{search_text}%")) |
                    (Customer.name.ilike(f"%{search_text}%"))
                )
                
            invoices = query.order_by(SalesMaster.date.desc(), SalesMaster.id.desc()).offset(self.history_offset).limit(25).all()
            
            if len(invoices) < 25:
                self.has_more_history = False
                
            start_row = self.history_table.rowCount()
            self.history_table.setRowCount(start_row + len(invoices))
            for offset_idx, p in enumerate(invoices):
                i = start_row + offset_idx
                self.history_table.setItem(i, 0, QTableWidgetItem(p.invoice_number))
                self.history_table.setItem(i, 1, QTableWidgetItem(p.date.strftime("%Y-%m-%d")))
                self.history_table.setItem(i, 2, QTableWidgetItem(p.customer.name))
                self.history_table.setItem(i, 3, QTableWidgetItem(f"₹{format_inr(p.total_amount)}"))
                self.history_table.setItem(i, 4, QTableWidgetItem(f"₹{format_inr(p.paid_amount)}"))
                self.history_table.setItem(i, 5, QTableWidgetItem(f"₹{format_inr(p.balance_receivable)}"))
                
                # Action Buttons
                actions_widget = QWidget()
                actions_layout = QHBoxLayout(actions_widget)
                actions_layout.setContentsMargins(6, 4, 6, 4)
                actions_layout.setSpacing(8)
                actions_layout.setAlignment(Qt.AlignCenter)
                
                view_btn = QPushButton("View")
                view_btn.setProperty("class", "btn-action-view")
                view_btn.clicked.connect(lambda checked, sid=p.id: self.view_invoice_details(sid))
                actions_layout.addWidget(view_btn)
                
                edit_btn = QPushButton("Edit")
                edit_btn.setProperty("class", "btn-action-edit")
                edit_btn.clicked.connect(lambda checked, sid=p.id: self.edit_sales_invoice(sid))
                actions_layout.addWidget(edit_btn)
                
                del_btn = QPushButton("Delete")
                del_btn.setProperty("class", "btn-action-delete")
                del_btn.clicked.connect(lambda checked, sid=p.id: self.delete_sales_invoice(sid))
                actions_layout.addWidget(del_btn)
                
                self.history_table.setCellWidget(i, 6, actions_widget)
                
        except Exception as e:
            print(f"Error loading sales history: {e}")
        finally:
            session.close()

    def view_invoice_details(self, sale_id):
        session = Session()
        try:
            sale = session.query(SalesMaster).get(sale_id)
            if not sale:
                QMessageBox.warning(self, "Error", "Invoice not found.")
                return

            dialog = QDialog(self)
            dialog.setWindowTitle(f"Invoice Details - {sale.invoice_number}")
            dialog.setMinimumSize(780, 480)
            
            dlg_layout = QVBoxLayout(dialog)
            
            # Header info
            info_frame = QFrame()
            info_frame.setProperty("class", "CardFrame")
            info_layout = QFormLayout(info_frame)
            info_layout.addRow("Invoice Number:", QLabel(sale.invoice_number))
            info_layout.addRow("Date:", QLabel(sale.date.strftime("%Y-%m-%d")))
            cust_name = sale.customer.name if sale.customer else "Unknown Customer (Deleted)"
            cust_mobile = sale.customer.mobile if sale.customer else "N/A"
            info_layout.addRow("Customer Name:", QLabel(cust_name))
            info_layout.addRow("Customer Contact:", QLabel(cust_mobile))
            godown_name = f"{sale.godown.name} ({sale.godown.code})" if sale.godown else "Main Shop (Default)"
            info_layout.addRow("Dispatch Location:", QLabel(godown_name))
            dlg_layout.addWidget(info_frame)
            
            # Items table
            items_table = QTableWidget()
            is_gst = bool(getattr(sale, 'gst_enabled', False))
            sale_tax_mode = effective_sale_tax_mode(sale)
            if is_gst:
                mode_disp = "Exclusive (Rate + Tax)" if sale_tax_mode == "exclusive" else "Inclusive (Rate = Amt + Tax)"
                info_layout.addRow("Tax Method:", QLabel(mode_disp))
            items = session.query(SalesItem).filter_by(sales_id=sale_id).all()
            header = items_table.horizontalHeader()
            if is_gst:
                rate_hdr = "Rate (₹)\n(GST Excl.)" if sale_tax_mode == "exclusive" else "Rate (₹)\n(GST Incl.)"
                items_table.setColumnCount(9)
                items_table.setHorizontalHeaderLabels([
                    "Serial No.", "Product Name", "Qty", "Unit",
                    rate_hdr, "Taxable Value (₹)", "GST %", "Tax Amount (₹)", "Total (₹)"
                ])
                header.setSectionResizeMode(QHeaderView.Interactive)
                header.setSectionResizeMode(1, QHeaderView.Stretch)
                items_table.setColumnWidth(0, 80)
                items_table.setColumnWidth(2, 48)
                items_table.setColumnWidth(3, 48)
                items_table.setColumnWidth(4, 95)
                items_table.setColumnWidth(5, 105)
                items_table.setColumnWidth(6, 52)
                items_table.setColumnWidth(7, 92)
                items_table.setColumnWidth(8, 82)
            else:
                items_table.setColumnCount(7)
                items_table.setHorizontalHeaderLabels(["Serial No.", "Product Name", "Qty", "Unit", "Rate (₹)", "Discount (₹)", "Total (₹)"])
                header.setSectionResizeMode(QHeaderView.Interactive)
                header.setSectionResizeMode(1, QHeaderView.Stretch)
                items_table.setColumnWidth(0, 85)
                items_table.setColumnWidth(2, 50)
                items_table.setColumnWidth(3, 55)
                items_table.setColumnWidth(4, 80)
                items_table.setColumnWidth(5, 80)
                items_table.setColumnWidth(6, 85)
            items_table.verticalHeader().setVisible(False)
            
            items_table.setRowCount(len(items))
            for i, item in enumerate(items):
                p_code = getattr(item, 'serial_no', None) or (item.product.product_code if item.product else "-")
                if item.product:
                    bm = getattr(item.product, 'brand_model', None) or getattr(item.product, 'brand', '') or ''
                    display_name = f"{item.product.name} ({bm})" if bm else item.product.name
                else:
                    display_name = f"Unknown Product (ID: {item.product_id})"
                rate_disp = float(item.rate or 0.0)
                items_table.setItem(i, 0, QTableWidgetItem(p_code))
                items_table.setItem(i, 1, QTableWidgetItem(display_name))
                items_table.setItem(i, 2, QTableWidgetItem(f"{item.qty:g}"))
                items_table.setItem(i, 3, QTableWidgetItem(getattr(item, 'unit', 'Pcs') or 'Pcs'))
                items_table.setItem(i, 4, QTableWidgetItem(f"{rate_disp:.2f}"))
                if is_gst:
                    g_rate = float(getattr(item, 'gst_rate', 0.0) or 0.0)
                    tax_val = float(getattr(item, 'taxable_value', 0.0) or 0.0)
                    tax_amt = float(getattr(item, 'tax_amount', 0.0) or 0.0)
                    line_tot = round(tax_val + tax_amt, 2) if (tax_val > 0 or tax_amt > 0) else max(0.0, (item.qty * rate_disp) - (item.discount or 0.0))
                    items_table.setItem(i, 5, QTableWidgetItem(f"{tax_val:.2f}"))
                    items_table.setItem(i, 6, QTableWidgetItem(f"{g_rate:g}%"))
                    items_table.setItem(i, 7, QTableWidgetItem(f"{tax_amt:.2f}"))
                    items_table.setItem(i, 8, QTableWidgetItem(f"{line_tot:.2f}"))
                else:
                    items_table.setItem(i, 5, QTableWidgetItem(f"{item.discount:.2f}"))
                    subtotal = max(0.0, (item.qty * rate_disp) - item.discount)
                    items_table.setItem(i, 6, QTableWidgetItem(f"{subtotal:.2f}"))
                
            dlg_layout.addWidget(items_table)
            
            # Totals
            totals_frame = QFrame()
            totals_layout = QFormLayout(totals_frame)
            if is_gst:
                totals_layout.addRow("Taxable Amount:", QLabel(f"₹{format_inr(getattr(sale, 'taxable_amount', 0.0) or 0.0)}"))
                if getattr(sale, 'gst_type', 'CGST+SGST') == 'IGST':
                    totals_layout.addRow("IGST:", QLabel(f"₹{format_inr(getattr(sale, 'total_igst', 0.0) or 0.0)}"))
                else:
                    totals_layout.addRow("CGST:", QLabel(f"₹{format_inr(getattr(sale, 'total_cgst', 0.0) or 0.0)}"))
                    totals_layout.addRow("SGST:", QLabel(f"₹{format_inr(getattr(sale, 'total_sgst', 0.0) or 0.0)}"))
                totals_layout.addRow("Total GST:", QLabel(f"₹{format_inr(getattr(sale, 'total_gst', 0.0) or 0.0)}"))
            ro_val = float(getattr(sale, 'round_off', 0.0) or 0.0)
            if abs(ro_val) > 0.001 or is_gst:
                totals_layout.addRow("Round Off:", QLabel(f"₹{ro_val:+.2f}"))
            totals_layout.addRow("Final Invoice Total:", QLabel(f"₹{format_inr(sale.total_amount)}"))
            totals_layout.addRow("Paid Amount:", QLabel(f"₹{format_inr(sale.paid_amount)}"))
            totals_layout.addRow("Balance Receivable:", QLabel(f"₹{format_inr(sale.balance_receivable)}"))
            dlg_layout.addWidget(totals_frame)
            
            # Bottom Buttons (Print Copy Selector, Print Invoice & Close)
            btn_layout = QHBoxLayout()
            copy_lbl = QLabel("Print Copy:")
            copy_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
            dlg_copies_combo = self._create_pdf_copies_combo(self.current_pdf_copies())
            btn_layout.addWidget(copy_lbl)
            btn_layout.addWidget(dlg_copies_combo)
            btn_layout.addStretch()
            
            print_btn = QPushButton("Print Invoice")
            print_btn.clicked.connect(lambda: self.print_sales_invoice(sale_id, pdf_copies=dlg_copies_combo.currentData()))
            btn_layout.addWidget(print_btn)
            
            close_btn = QPushButton("Close")
            close_btn.setProperty("class", "btn-secondary")
            close_btn.clicked.connect(dialog.accept)
            btn_layout.addWidget(close_btn)
            
            dlg_layout.addLayout(btn_layout)
            
            dialog.exec()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to load invoice details: {e}")
        finally:
            session.close()

    def _create_pdf_copies_combo(self, default_mode=None):
        combo = QComboBox()
        combo.addItem("Original & Duplicate", "both")
        combo.addItem("Original Only", "original")
        combo.addItem("80mm Thermal POS", "thermal")
        combo.setStyleSheet("QComboBox { min-height: 26px; max-height: 26px; padding: 2px 8px; font-size: 11.5px; }")
        combo.setMinimumWidth(155)
        combo.view().setMinimumWidth(175)
        if default_mode:
            idx = combo.findData(default_mode)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        return combo

    def print_sales_invoice(self, sale_id, pdf_copies=None):
        session = Session()
        try:
            sale = session.query(SalesMaster).get(sale_id)
            if not sale:
                QMessageBox.warning(self, "Error", "Invoice not found.")
                return

            pdf_items = []
            gst_active = bool(getattr(sale, 'gst_enabled', False))
            gst_type = getattr(sale, 'gst_type', 'CGST+SGST') or 'CGST+SGST'
            sale_tax_mode = effective_sale_tax_mode(sale)
            for item in sale.items:
                if item.product:
                    bm = getattr(item.product, 'brand_model', None) or getattr(item.product, 'brand', '') or ''
                    p_name = f"{item.product.name} ({bm})" if bm and bm.lower() not in item.product.name.lower() else item.product.name
                else:
                    p_name = f"Unknown Product (ID: {item.product_id})"

                g_rate = float(getattr(item, 'gst_rate', 0.0) or 0.0)
                calc = calculate_gst_line(
                    rate=item.rate,
                    qty=item.qty,
                    gst_rate=g_rate,
                    gst_type=gst_type,
                    gst_enabled=gst_active,
                    discount=item.discount or 0.0,
                    tax_mode=sale_tax_mode,
                )
                stored_taxable = getattr(item, 'taxable_value', None)
                stored_tax = getattr(item, 'tax_amount', None)
                taxable_val = float(stored_taxable) if (stored_taxable is not None and stored_taxable > 0) else calc["taxable_value"]
                tax_amt = float(stored_tax) if (stored_tax is not None and (stored_tax > 0 or not gst_active or g_rate == 0)) else calc["tax_amount"]
                unit_name = getattr(item, 'unit', 'Pcs') or 'Pcs'
                hsn_val = getattr(item, 'hsn_code', None) or (getattr(item.product, 'hsn_code', None) if item.product else None) or ""
                sn_val = getattr(item, 'serial_no', None) or ""

                pdf_items.append({
                    "name": p_name,
                    "serial_no": sn_val,
                    "hsn_code": hsn_val,
                    "qty_num": item.qty,
                    "unit": unit_name,
                    "qty": f"{item.qty:g} {unit_name}",
                    "rate": calc["rate_excl"],
                    "rate_incl_tax": calc["rate_incl"],
                    "discount": item.discount,
                    "gst_rate": g_rate,
                    "cgst_amount": float(getattr(item, 'cgst_amount', calc["cgst_amount"]) or calc["cgst_amount"]),
                    "sgst_amount": float(getattr(item, 'sgst_amount', calc["sgst_amount"]) or calc["sgst_amount"]),
                    "igst_amount": float(getattr(item, 'igst_amount', calc["igst_amount"]) or calc["igst_amount"]),
                    "tax_amount": tax_amt,
                    "taxable_value": taxable_val,
                    "total": round(taxable_val + tax_amt, 2) if gst_active else calc["total"]
                })

            pdf_data = self._build_invoice_pdf_data(session, sale, pdf_items, sale.customer)
            if pdf_copies is not None:
                pdf_data["pdf_copies"] = pdf_copies

            from database import get_company_invoices_dir
            inv_dir = get_company_invoices_dir()
            path = os.path.abspath(os.path.join(inv_dir, f"{sale.invoice_number}.pdf"))
            self._generate_sale_pdf_by_mode(pdf_data, path)
            
            QMessageBox.information(self, "Success", f"Invoice PDF generated at:\n{path}")
            
            # Auto-open
            try:
                os.startfile(path)
            except Exception as e:
                print(f"Could not auto-open PDF: {e}")
                
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to print/generate PDF: {e}")
        finally:
            session.close()

    def delete_sales_invoice(self, sale_id):
        confirm = QMessageBox.question(
            self, "Confirm Delete", 
            "Are you sure you want to delete this invoice?\nAll inventory stock and customer outstanding adjustments will be reverted.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return
            
        session = Session()
        try:
            sale = session.query(SalesMaster).get(sale_id)
            if not sale:
                QMessageBox.warning(self, "Error", "Invoice not found.")
                session.close()
                return

            from database import validate_period_open, record_audit_log
            from utils.accounting import delete_journal_voucher
            ok_p, msg_p = validate_period_open(sale.date, session=session)
            if not ok_p:
                QMessageBox.warning(self, "Period Locked", msg_p)
                session.close()
                return

            from models import ProductSerial, SalesReturnMaster
            linked_ret = session.query(SalesReturnMaster).filter_by(sales_id=sale.id).first()
            if linked_ret:
                QMessageBox.warning(self, "Cannot Delete", f"Cannot delete invoice '{sale.invoice_number}' because Credit Note '{linked_ret.return_number}' is linked to it.")
                session.close()
                return
            for ps in session.query(ProductSerial).filter_by(sales_id=sale.id).all():
                ps.status = "InStock"
                ps.sales_id = None
                
            # Revert inventory stock
            for item in sale.items:
                prod = session.query(Product).get(item.product_id)
                if prod:
                    b_qty = item.base_qty if item.base_qty is not None else item.qty
                    prod.stock_qty += b_qty
                    if sale.godown_id:
                        adjust_godown_stock(session, sale.godown_id, item.product_id, +b_qty)
                    
            # Revert customer outstanding balance
            customer = session.query(Customer).get(sale.customer_id)
            if customer:
                customer.outstanding_balance -= sale.balance_receivable
                
            # Revert/delete ledger entries (CashTransaction/BankTransaction)
            cash_txs = session.query(CashTransaction).filter_by(source_type='sale', source_id=sale.id).all()
            for tx in cash_txs:
                session.delete(tx)
                
            bank_txs = session.query(BankTransaction).filter_by(source_type='sale', source_id=sale.id).all()
            for tx in bank_txs:
                # Revert bank account balance
                bank = session.query(BankAccount).get(tx.account_id)
                if bank:
                    bank.balance -= tx.amount
                session.delete(tx)
                
            # Delete payments logged against this sales invoice
            from models import Payment
            payments = session.query(Payment).filter_by(sales_id=sale.id).all()
            for p_rec in payments:
                # Revert CashTransaction and BankTransaction of the payment
                p_cash_txs = session.query(CashTransaction).filter_by(source_type='payment', source_id=p_rec.id).all()
                for tx in p_cash_txs:
                    session.delete(tx)
                p_bank_txs = session.query(BankTransaction).filter_by(source_type='payment', source_id=p_rec.id).all()
                for tx in p_bank_txs:
                    bank = session.query(BankAccount).get(tx.account_id)
                    if bank:
                        bank.balance -= tx.amount
                    session.delete(tx)
                delete_journal_voucher(session, "payment", p_rec.id)
                session.delete(p_rec)

            # Delete SalesMaster (which cascades to delete SalesItems)
            s_id = sale.id
            s_inv = sale.invoice_number
            delete_journal_voucher(session, "sale", s_id)
            session.delete(sale)
            record_audit_log(session, "DELETE_SALE", "SalesMaster", entity_id=s_id, summary=f"Deleted Sales Invoice {s_inv}")
            
            session.commit()
            QMessageBox.information(self, "Success", "Invoice deleted and related records reverted successfully.")
            self.load_history()
            self.refresh_data()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Failed to delete invoice: {e}")
        finally:
            session.close()

    def edit_sales_invoice(self, sale_id):
        session = Session()
        try:
            sale = session.query(SalesMaster).get(sale_id)
            if not sale:
                QMessageBox.warning(self, "Error", "Invoice not found.")
                return
                
            # Switch to entry tab
            self.tabs.setCurrentIndex(0)
            
            # Set editing states
            self.editing_sales_id = sale.id
            self.save_btn.setText("Update & Print Invoice")
            self.save_btn.setProperty("class", "btn-warning")
            self.save_btn.style().unpolish(self.save_btn)
            self.save_btn.style().polish(self.save_btn)
            
            self.cancel_edit_btn.setVisible(True)
            
            # Load invoice parameters
            self.invoice_input.setText(sale.invoice_number)
            self.invoice_input.setEnabled(False)  # Disabled to preserve identifier integrity
            
            self.date_input.setDate(QDate(sale.date.year, sale.date.month, sale.date.day))
            
            # Set customer
            idx = self.customer_combo.findData(sale.customer_id)
            if idx >= 0:
                self.customer_combo.setCurrentIndex(idx)

            # Set godown
            if sale.godown_id:
                g_idx = self.godown_combo.findData(sale.godown_id)
                if g_idx >= 0:
                    self.godown_combo.setCurrentIndex(g_idx)
            else:
                self.godown_combo.setCurrentIndex(0)
                
            # Set payment mode
            cash_tx = session.query(CashTransaction).filter_by(source_type='sale', source_id=sale.id).first()
            bank_tx = session.query(BankTransaction).filter_by(source_type='sale', source_id=sale.id).first()
            
            if bank_tx:
                self.pay_mode_combo.setCurrentText("Bank")
                self.bank_combo.setEnabled(True)
                b_idx = self.bank_combo.findData(bank_tx.account_id)
                if b_idx >= 0:
                    self.bank_combo.setCurrentIndex(b_idx)
            else:
                self.pay_mode_combo.setCurrentText("Cash")
                self.bank_combo.setEnabled(False)
                
            self.paid_input.setValue(sale.paid_amount)
            
            # Load GST settings & dispatch fields
            is_gst = getattr(sale, 'gst_enabled', False) or False
            sale_tax_mode = effective_sale_tax_mode(sale)
            self.gst_enabled_checkbox.setChecked(is_gst)
            if hasattr(self, 'tax_mode_combo'):
                self.tax_mode_combo.blockSignals(True)
                tm_idx = self.tax_mode_combo.findData(sale_tax_mode)
                if tm_idx >= 0:
                    self.tax_mode_combo.setCurrentIndex(tm_idx)
                self.tax_mode_combo.blockSignals(False)
            if hasattr(self, 'gst_type_combo'):
                self.gst_type_combo.setCurrentText(getattr(sale, 'gst_type', 'CGST+SGST') or 'CGST+SGST')
            if hasattr(self, 'auto_round_off_check'):
                self.auto_round_off_check.setChecked(abs(float(getattr(sale, 'round_off', 0.0) or 0.0)) > 0.001)
            has_dispatch = False
            for attr, widget in self._dispatch_field_map():
                val = getattr(sale, attr, '') or ''
                widget.setText(val)
                if val:
                    has_dispatch = True
            if hasattr(self, 'dispatch_toggle_btn'):
                self.dispatch_toggle_btn.setChecked(has_dispatch)

            # Load items
            self.invoice_items = []
            for item in sale.items:
                b_qty = item.base_qty if item.base_qty is not None else item.qty
                g_rate = float(getattr(item, 'gst_rate', 0.0) or 0.0)
                calc = calculate_gst_line(
                    rate=item.rate,
                    qty=item.qty,
                    gst_rate=g_rate,
                    gst_type=getattr(sale, 'gst_type', 'CGST+SGST') or 'CGST+SGST',
                    gst_enabled=is_gst,
                    discount=item.discount or 0.0,
                    tax_mode=sale_tax_mode,
                )
                self.invoice_items.append({
                    "product_id": item.product_id,
                    "product_code": item.product.product_code if item.product else "-",
                    "serial_no": getattr(item, 'serial_no', '') or '',
                    "hsn_code": getattr(item, 'hsn_code', '') or (item.product.hsn_code if item.product else '') or '',
                    "name": item.product.name if item.product else f"Unknown Product (ID: {item.product_id})",
                    "qty": item.qty,
                    "base_qty": b_qty,
                    "unit": getattr(item, 'unit', 'Pcs') or 'Pcs',
                    "rate": float(item.rate or 0.0),
                    "discount": item.discount,
                    "gst_rate": g_rate,
                    "tax_amount": float(getattr(item, 'tax_amount', calc["tax_amount"]) or calc["tax_amount"]),
                    "taxable_value": float(getattr(item, 'taxable_value', calc["taxable_value"]) or calc["taxable_value"])
                })
                
            self.apply_gst_visibility()
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to load invoice for editing: {e}")
        finally:
            session.close()

    def cancel_edit_mode(self):
        self.editing_sales_id = None
        self.save_btn.setText("Save && Print Invoice")
        self.save_btn.setProperty("class", "btn-success")
        self.save_btn.style().unpolish(self.save_btn)
        self.save_btn.style().polish(self.save_btn)
        self.cancel_edit_btn.setVisible(False)
        if hasattr(self, 'save_bottom_btn'):
            self.save_bottom_btn.setText("Save && Print Invoice")
            self.save_bottom_btn.setProperty("class", "btn-success")
            self.save_bottom_btn.style().unpolish(self.save_bottom_btn)
            self.save_bottom_btn.style().polish(self.save_bottom_btn)
        if hasattr(self, 'cancel_bottom_btn'):
            self.cancel_bottom_btn.setVisible(False)
        self.invoice_input.setEnabled(True)
        
        # Clear fields
        self.invoice_items.clear()
        self.update_table()
        self.invoice_input.clear()
        self.pay_mode_combo.setCurrentText("Cash")
        self.toggle_bank_account("Cash")
        self.paid_input.setValue(0.0)
        self.qty_input.setValue(1)
        self.discount_input.setValue(0.0)
        self._reset_dispatch_fields()
        self.refresh_data()

    def _generate_sale_pdf_by_mode(self, pdf_data, output_path):
        if pdf_data.get("pdf_copies") == "thermal":
            from utils.pdf_generator import generate_thermal_sales_pdf
            shop_info = {
                "shop_name": pdf_data.get("shop_name", ""),
                "address": pdf_data.get("shop_address", ""),
                "phone": pdf_data.get("shop_contact", ""),
                "gstin": pdf_data.get("shop_gst", ""),
            }
            th_items = []
            for it in pdf_data.get("items", []):
                th_items.append({
                    "product_name": it.get("name", ""),
                    "serial_no": it.get("serial_no", ""),
                    "quantity": it.get("qty_num", 1),
                    "unit_price": it.get("rate_incl_tax", it.get("rate", 0.0)),
                    "total_price": it.get("total", 0.0),
                })
            th_inv = {
                "invoice_no": pdf_data.get("invoice_number", ""),
                "date": pdf_data.get("date", ""),
                "customer_name": pdf_data.get("customer_name", ""),
                "customer_phone": pdf_data.get("customer_mobile", ""),
                "gst_enabled": pdf_data.get("gst_enabled", False),
                "taxable_amount": pdf_data.get("taxable_amount", 0.0),
                "total_cgst": pdf_data.get("total_cgst", 0.0),
                "total_sgst": pdf_data.get("total_sgst", 0.0),
                "total_igst": pdf_data.get("total_igst", 0.0),
                "discount": pdf_data.get("discount", 0.0),
                "round_off": pdf_data.get("round_off", 0.0),
                "total_amount": pdf_data.get("total_amount", 0.0),
                "paid_amount": pdf_data.get("paid_amount", 0.0),
                "balance": pdf_data.get("balance", 0.0),
            }
            generate_thermal_sales_pdf(th_inv, th_items, shop_info, output_path)
        else:
            generate_sales_pdf(pdf_data, output_path)

    def share_invoice_whatsapp(self):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        from urllib.parse import quote
        inv_no = self.invoice_input.text().strip() or "Draft"
        cust_id = self.customer_combo.currentData() if hasattr(self, 'customer_combo') else None
        phone = ""
        cust_name = self.customer_combo.currentText() if hasattr(self, 'customer_combo') else "Customer"
        shop_name = "Shop"
        session = Session()
        try:
            s_row = session.query(Setting).filter_by(key='shop_name').first()
            if s_row and s_row.value:
                shop_name = s_row.value
            if cust_id:
                c_obj = session.query(Customer).get(cust_id)
                if c_obj:
                    cust_name = c_obj.name or cust_name
                    digits = "".join(ch for ch in (c_obj.mobile or "") if ch.isdigit())
                    if len(digits) == 10:
                        phone = "91" + digits
                    elif len(digits) >= 11:
                        phone = digits
        finally:
            session.close()

        _, _, _, _, _, _, _, _, total = self._compute_totals()
        paid = self.paid_input.value() if hasattr(self, 'paid_input') else 0.0
        bal = max(0.0, total - paid)
        msg = (
            f"Hello {cust_name},\n"
            f"Thank you for shopping with {shop_name}!\n"
            f"Invoice No: {inv_no}\n"
            f"Total: Rs. {total:,.2f}\n"
            f"Paid: Rs. {paid:,.2f}\n"
            f"Balance Due: Rs. {bal:,.2f}"
        )
        base_url = f"https://wa.me/{phone}?text={quote(msg)}" if phone else f"https://wa.me/?text={quote(msg)}"
        QDesktopServices.openUrl(QUrl(base_url))

    def load_from_quotation(self, q_data):
        """Pre-fill Sales Invoice from a Quotation / Proforma / Delivery Challan dict."""
        self.cancel_edit_mode()
        self.tabs.setCurrentIndex(0)
        if q_data.get("customer_id"):
            idx = self.customer_combo.findData(q_data["customer_id"])
            if idx >= 0:
                self.customer_combo.setCurrentIndex(idx)
        self.discount_input.setValue(float(q_data.get("discount", 0.0) or 0.0))
        self.invoice_items = []
        for it in q_data.get("items", []):
            p_cache = self.products_cache.get(it.get("product_id"))
            self.invoice_items.append({
                "product_id": it.get("product_id"),
                "product_code": p_cache.product_code if p_cache else "-",
                "serial_no": "",
                "hsn_code": (p_cache.hsn_code if p_cache else "") or "",
                "name": it.get("name") or (p_cache.name if p_cache else "Item"),
                "category": p_cache.category if p_cache else "-",
                "qty": float(it.get("qty", 1.0) or 1.0),
                "base_qty": float(it.get("qty", 1.0) or 1.0),
                "unit": it.get("unit", "Pcs"),
                "rate": float(it.get("rate", 0.0) or 0.0),
                "discount": float(it.get("discount", 0.0) or 0.0),
                "gst_rate": float(it.get("gst_rate", 18.0) or 0.0),
            })
        self.update_table()
        self.update_summary()
