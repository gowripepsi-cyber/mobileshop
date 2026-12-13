from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QLineEdit,
    QPushButton, QCheckBox, QMessageBox, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QFrame
)
from PySide6.QtCore import Qt
from database import (
    load_companies_registry, get_active_company, create_company,
    switch_company_db, delete_company,
    is_login_company_controls_enabled, set_login_company_controls_enabled
)
from utils.formatters import get_state_from_gstin


def style_login_company_toggle_btn(btn: QPushButton, enabled: bool):
    """Apply consistent label and style for toggling login company selector & + New button."""
    if enabled:
        btn.setText("Enabled (Click to Disable)")
        btn.setStyleSheet(
            "background-color: #dcfce7; color: #166534; font-weight: bold; "
            "border: 1px solid #86efac; border-radius: 6px; padding: 0px 12px;"
        )
    else:
        btn.setText("Disabled (Click to Enable)")
        btn.setStyleSheet(
            "background-color: #fee2e2; color: #991b1b; font-weight: bold; "
            "border: 1px solid #fca5a5; border-radius: 6px; padding: 0px 12px;"
        )


class CreateCompanyDialog(QDialog):
    """Dialog to create a new isolated company database with basic shop and admin details."""

    def __init__(self, activate_on_create=True, parent=None):
        super().__init__(parent)
        self.activate_on_create = activate_on_create
        self.created_company = None
        self.setWindowTitle("Create New Company")
        self.setMinimumSize(460, 400)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        title = QLabel("Create New Company / Business Profile")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a;")
        layout.addWidget(title)

        sub = QLabel("Each company gets its own isolated database for bills, inventory, accounts, and GST reports.")
        sub.setWordWrap(True)
        sub.setStyleSheet("font-size: 12px; color: #64748b;")
        layout.addWidget(sub)

        card = QFrame()
        card.setProperty("class", "CardFrame")
        form = QFormLayout(card)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("e.g. SUN MOBILES PVT LTD")
        form.addRow("Company Name *:", self.name_input)

        self.contact_input = QLineEdit()
        self.contact_input.setPlaceholderText("e.g. 9876543210")
        form.addRow("Contact Number:", self.contact_input)

        self.address_input = QLineEdit()
        self.address_input.setPlaceholderText("Billing address")
        form.addRow("Address:", self.address_input)

        self.gst_input = QLineEdit()
        self.gst_input.setPlaceholderText("e.g. 33AAAAA0000A1Z5 (Optional)")
        self.gst_input.textChanged.connect(self._update_state_hint)
        form.addRow("GSTIN:", self.gst_input)

        self.state_hint = QLabel("")
        self.state_hint.setStyleSheet("font-size: 11px; color: #059669; font-weight: 600;")
        self.state_hint.setVisible(False)
        form.addRow("", self.state_hint)

        self.gst_checkbox = QCheckBox("Enable GST Taxation System")
        self.gst_checkbox.setChecked(True)
        form.addRow("GST Billing:", self.gst_checkbox)

        self.admin_user_input = QLineEdit("admin")
        form.addRow("Admin Username:", self.admin_user_input)

        self.admin_pass_input = QLineEdit("admin")
        self.admin_pass_input.setEchoMode(QLineEdit.Password)
        form.addRow("Admin Password:", self.admin_pass_input)

        layout.addWidget(card)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setProperty("class", "btn-secondary")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        create_btn = QPushButton("Create Company")
        create_btn.setProperty("class", "btn-success")
        create_btn.setStyleSheet("padding: 8px 18px; font-weight: bold;")
        create_btn.clicked.connect(self._handle_create)
        btn_row.addWidget(create_btn)

        layout.addLayout(btn_row)

    def _update_state_hint(self, text):
        st, code = get_state_from_gstin(text)
        if st:
            self.state_hint.setText(f"Detected State: {st} (Code: {code})")
            self.state_hint.setVisible(True)
        else:
            self.state_hint.setVisible(False)

    def _handle_create(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Validation Error", "Please enter a Company Name.")
            self.name_input.setFocus()
            return
        try:
            self.created_company = create_company(
                name=name,
                contact=self.contact_input.text().strip(),
                address=self.address_input.text().strip(),
                gst=self.gst_input.text().strip(),
                enable_gst=self.gst_checkbox.isChecked(),
                admin_username=self.admin_user_input.text().strip() or "admin",
                admin_password=self.admin_pass_input.text() or "admin",
                activate=self.activate_on_create,
            )
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to create company: {e}")


class CompanyManagerDialog(QDialog):
    """Manage companies, create new ones, or switch the active company."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.switched_company = None
        self.setWindowTitle("Companies — Create / Switch Company")
        self.setMinimumSize(860, 440)
        self._init_ui()
        self._load_companies()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("Select or Create Company")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #0f172a;")
        top.addWidget(title)
        top.addStretch()

        new_btn = QPushButton("+ Create New Company")
        new_btn.setProperty("class", "btn-success")
        new_btn.setStyleSheet("padding: 7px 14px; font-weight: bold;")
        new_btn.clicked.connect(self._create_new)
        top.addWidget(new_btn)
        layout.addLayout(top)

        toggle_row = QHBoxLayout()
        toggle_lbl = QLabel("Login Company Selector & + New Button:")
        toggle_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569;")
        toggle_row.addWidget(toggle_lbl)
        self.login_toggle_btn = QPushButton()
        self.login_toggle_btn.setFixedHeight(32)
        self.login_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.login_toggle_btn.setToolTip("Enable or disable Company dropdown and + New Company button on the Login screen")
        self.login_toggle_btn.clicked.connect(self._toggle_login_controls)
        style_login_company_toggle_btn(self.login_toggle_btn, is_login_company_controls_enabled())
        toggle_row.addWidget(self.login_toggle_btn)
        toggle_row.addStretch()
        layout.addLayout(toggle_row)

        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Company Name", "Created", "Database File", "Status"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.Interactive)
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setColumnWidth(1, 130)
        self.table.setColumnWidth(2, 180)
        self.table.setColumnWidth(3, 95)
        self.table.doubleClicked.connect(self._switch_selected)
        layout.addWidget(self.table, 1)

        btn_row = QHBoxLayout()
        self.delete_btn = QPushButton("Delete Selected")
        self.delete_btn.setProperty("class", "btn-action-delete")
        self.delete_btn.clicked.connect(self._delete_selected)
        btn_row.addWidget(self.delete_btn)

        btn_row.addStretch()

        close_btn = QPushButton("Close")
        close_btn.setProperty("class", "btn-secondary")
        close_btn.clicked.connect(self.reject)
        btn_row.addWidget(close_btn)

        switch_btn = QPushButton("Switch to Company")
        switch_btn.setProperty("class", "btn-primary")
        switch_btn.setStyleSheet("padding: 8px 16px; font-weight: bold;")
        switch_btn.clicked.connect(self._switch_selected)
        btn_row.addWidget(switch_btn)

        layout.addLayout(btn_row)

    def _toggle_login_controls(self):
        new_state = not is_login_company_controls_enabled()
        set_login_company_controls_enabled(new_state)
        style_login_company_toggle_btn(self.login_toggle_btn, new_state)

    def _load_companies(self):
        reg = load_companies_registry()
        active_id = reg.get("active_company_id")
        companies = reg.get("companies", [])
        self.table.setRowCount(len(companies))
        for i, c in enumerate(companies):
            is_active = (c.get("id") == active_id)
            name_item = QTableWidgetItem(c.get("name", ""))
            name_item.setData(Qt.UserRole, c.get("id"))
            self.table.setItem(i, 0, name_item)
            self.table.setItem(i, 1, QTableWidgetItem(c.get("created_at", "-")))
            self.table.setItem(i, 2, QTableWidgetItem(c.get("db_path", "")))
            status_item = QTableWidgetItem("Active" if is_active else "Ready")
            status_item.setTextAlignment(Qt.AlignCenter)
            if is_active:
                status_item.setForeground(Qt.darkGreen)
            self.table.setItem(i, 3, status_item)
            if is_active:
                self.table.selectRow(i)

    def _selected_company_id(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.UserRole) if item else None

    def _create_new(self):
        dlg = CreateCompanyDialog(activate_on_create=False, parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.created_company:
            comp = dlg.created_company
            self._load_companies()
            ask = QMessageBox.question(
                self, "Company Created",
                f"Company '{comp['name']}' created successfully!\n\nDo you want to switch to '{comp['name']}' now?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes
            )
            if ask == QMessageBox.Yes:
                self.switched_company = switch_company_db(comp["id"])
                self.accept()

    def _switch_selected(self):
        comp_id = self._selected_company_id()
        if not comp_id:
            QMessageBox.warning(self, "Select Company", "Please select a company from the list.")
            return
        active = get_active_company()
        if comp_id == active.get("id"):
            QMessageBox.information(self, "Already Active", f"'{active.get('name')}' is already the active company.")
            return
        try:
            self.switched_company = switch_company_db(comp_id)
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to switch company: {e}")

    def _delete_selected(self):
        comp_id = self._selected_company_id()
        if not comp_id:
            return
        row = self.table.currentRow()
        comp_name = self.table.item(row, 0).text() if row >= 0 else ""
        active = get_active_company()
        if comp_id == active.get("id"):
            QMessageBox.warning(self, "Cannot Delete Active Company", "Switch to another company before deleting this one.")
            return
        confirm = QMessageBox.warning(
            self, "Confirm Delete Company",
            f"Are you sure you want to permanently delete company '{comp_name}' and all its data?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return
        try:
            delete_company(comp_id)
            self._load_companies()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to delete company: {e}")
