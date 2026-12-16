from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem, 
                             QPushButton, QLineEdit, QLabel, QDialog, QFormLayout, QMessageBox, QHeaderView)
from PySide6.QtCore import Qt
from utils.formatters import format_inr
from database import Session
from models import Supplier

class SupplierDialog(QDialog):
    def __init__(self, supplier=None, initial_name="", parent=None):
        super().__init__(parent)
        self.supplier = supplier
        self.initial_name = initial_name
        self.setWindowTitle("Edit Supplier" if supplier else "Add New Supplier")
        self.setFixedSize(450, 540)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        form_layout = QFormLayout()

        self.name_input = QLineEdit()
        self.mobile_input = QLineEdit()
        self.address_input = QLineEdit()
        self.gst_input = QLineEdit()
        self.gst_input.setPlaceholderText("e.g. 33AAAAA0000A1Z5")
        self.pan_input = QLineEdit()
        self.pan_input.setPlaceholderText("e.g. AAAAA0000A (optional)")
        
        self.bank_name_input = QLineEdit()
        self.account_number_input = QLineEdit()
        self.ifsc_code_input = QLineEdit()
        self.upi_id_input = QLineEdit()
        
        self.outstanding_input = QLineEdit()
        self.outstanding_input.setProperty("is_amount", True)
        self.outstanding_input.setText("0.00")
        self.credit_days_input = QLineEdit()
        self.credit_days_input.setText("0")

        if not self.supplier and self.initial_name:
            self.name_input.setText(self.initial_name)

        form_layout.addRow("Supplier Name *:", self.name_input)
        form_layout.addRow("Contact Number *:", self.mobile_input)
        form_layout.addRow("Address:", self.address_input)
        form_layout.addRow("GSTIN (Optional):", self.gst_input)
        form_layout.addRow("PAN (Optional):", self.pan_input)
        form_layout.addRow("Bank Name:", self.bank_name_input)
        form_layout.addRow("Account Number:", self.account_number_input)
        form_layout.addRow("IFSC Code:", self.ifsc_code_input)
        form_layout.addRow("UPI ID:", self.upi_id_input)
        form_layout.addRow("Outstanding Balance (₹):", self.outstanding_input)
        form_layout.addRow("Payment Terms (Days):", self.credit_days_input)

        layout.addLayout(form_layout)

        # Buttons
        btn_layout = QHBoxLayout()
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self.handle_save)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setProperty("class", "btn-secondary")
        self.cancel_btn.clicked.connect(self.reject)

        btn_layout.addWidget(self.save_btn)
        btn_layout.addWidget(self.cancel_btn)
        layout.addLayout(btn_layout)

        # Populate if editing
        if self.supplier:
            self.name_input.setText(self.supplier.name)
            self.mobile_input.setText(self.supplier.mobile)
            self.address_input.setText(self.supplier.address or "")
            self.gst_input.setText(self.supplier.gst or "")
            self.pan_input.setText(getattr(self.supplier, "pan", "") or "")
            self.bank_name_input.setText(self.supplier.bank_name or "")
            self.account_number_input.setText(self.supplier.account_number or "")
            self.ifsc_code_input.setText(self.supplier.ifsc_code or "")
            self.upi_id_input.setText(self.supplier.upi_id or "")
            self.outstanding_input.setText(str(self.supplier.outstanding_balance))
            self.credit_days_input.setText(str(int(getattr(self.supplier, "credit_days", 0) or 0)))

    def handle_save(self):
        name = self.name_input.text().strip()
        mobile = self.mobile_input.text().strip()
        address = self.address_input.text().strip() or None
        gst = self.gst_input.text().strip().upper() or None
        pan = self.pan_input.text().strip().upper() or None
        bank_name = self.bank_name_input.text().strip() or None
        account_number = self.account_number_input.text().strip() or None
        ifsc_code = self.ifsc_code_input.text().strip() or None
        upi_id = self.upi_id_input.text().strip() or None

        if not name or not mobile:
            QMessageBox.warning(self, "Validation Error", "Please fill in Name and Contact Number.")
            return

        if gst:
            from utils.formatters import validate_gstin
            ok_g, msg_g = validate_gstin(gst, allow_empty=True)
            if not ok_g:
                QMessageBox.warning(self, "Invalid GSTIN", msg_g)
                return

        try:
            outstanding = float(self.outstanding_input.text())
            credit_days = max(0, int(float(self.credit_days_input.text() or 0)))
        except ValueError:
            QMessageBox.warning(self, "Validation Error", "Outstanding balance and Payment Terms must be numeric.")
            return

        session = Session()
        try:
            dup_q = session.query(Supplier).filter(Supplier.mobile == mobile)
            if self.supplier:
                dup_q = dup_q.filter(Supplier.id != self.supplier.id)
            if dup_q.first():
                QMessageBox.warning(self, "Duplicate Supplier", f"Another supplier with contact number '{mobile}' already exists.")
                return

            from database import record_audit_log
            if self.supplier:
                supp = session.query(Supplier).get(self.supplier.id)
                supp.name = name
                supp.mobile = mobile
                supp.address = address
                supp.gst = gst
                supp.pan = pan
                supp.bank_name = bank_name
                supp.account_number = account_number
                supp.ifsc_code = ifsc_code
                supp.upi_id = upi_id
                supp.outstanding_balance = outstanding
                supp.credit_days = credit_days
                self.saved_supplier_id = supp.id
                self.saved_supplier_name = supp.name
                record_audit_log(session, "UPDATE_SUPPLIER", "Supplier", entity_id=supp.id, summary=f"Updated Supplier {name} ({mobile})")
            else:
                new_supp = Supplier(
                    name=name, mobile=mobile, address=address, gst=gst, pan=pan,
                    bank_name=bank_name, account_number=account_number,
                    ifsc_code=ifsc_code, upi_id=upi_id,
                    outstanding_balance=outstanding, credit_days=credit_days
                )
                session.add(new_supp)
                session.flush()
                self.saved_supplier_id = new_supp.id
                self.saved_supplier_name = new_supp.name
                record_audit_log(session, "CREATE_SUPPLIER", "Supplier", entity_id=new_supp.id, summary=f"Created Supplier {name} ({mobile})")

            session.commit()
            self.accept()
        except Exception as e:
            session.rollback()
            QMessageBox.critical(self, "Error", f"Could not save supplier: {e}")
        finally:
            session.close()


class SuppliersView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        # Top search and buttons
        top_bar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search suppliers by name, contact number, or GSTIN...")
        self.search_input.textChanged.connect(self.refresh_data)
        top_bar.addWidget(self.search_input, 4)

        self.add_btn = QPushButton("Add Supplier (Ctrl+N)")
        self.add_btn.setToolTip("Add new supplier (Ctrl+N)")
        self.add_btn.clicked.connect(self.add_supplier)
        top_bar.addWidget(self.add_btn, 1)

        self.edit_btn = QPushButton("Edit Supplier")
        self.edit_btn.setProperty("class", "btn-secondary")
        self.edit_btn.clicked.connect(self.edit_supplier)
        top_bar.addWidget(self.edit_btn, 1)

        self.ledger_btn = QPushButton("View Ledger")
        self.ledger_btn.setProperty("class", "btn-warning")
        self.ledger_btn.clicked.connect(self.view_ledger)
        top_bar.addWidget(self.ledger_btn, 1)

        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setProperty("class", "btn-danger")
        self.delete_btn.clicked.connect(self.delete_supplier)
        top_bar.addWidget(self.delete_btn, 1)

        layout.addLayout(top_bar)

        # Table
        self.table = QTableWidget()
        self.table.setColumnCount(8)
        self.table.setHorizontalHeaderLabels([
            "ID", "Supplier Name", "Contact Number", "Address", "GSTIN", "Bank Details", "UPI ID", "Outstanding Balance"
        ])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.doubleClicked.connect(self.edit_supplier)
        layout.addWidget(self.table)

    def refresh_data(self):
        search_txt = self.search_input.text().strip()
        session = Session()
        try:
            query = session.query(Supplier)
            if search_txt:
                query = query.filter(
                    Supplier.name.like(f"%{search_txt}%") |
                    Supplier.mobile.like(f"%{search_txt}%") |
                    Supplier.gst.like(f"%{search_txt}%")
                )
            suppliers = query.all()

            self.table.setRowCount(len(suppliers))
            for i, s in enumerate(suppliers):
                self.table.setItem(i, 0, QTableWidgetItem(str(s.id)))
                self.table.setItem(i, 1, QTableWidgetItem(s.name))
                self.table.setItem(i, 2, QTableWidgetItem(s.mobile))
                self.table.setItem(i, 3, QTableWidgetItem(s.address or "-"))
                self.table.setItem(i, 4, QTableWidgetItem(s.gst or "-"))
                
                # Bank Details
                bank_info = "-"
                if s.bank_name or s.account_number:
                    bank_name = s.bank_name or "N/A"
                    acc_num = s.account_number or "N/A"
                    ifsc = f" (IFSC: {s.ifsc_code})" if s.ifsc_code else ""
                    bank_info = f"{bank_name} - {acc_num}{ifsc}"
                self.table.setItem(i, 5, QTableWidgetItem(bank_info))
                
                # UPI ID
                self.table.setItem(i, 6, QTableWidgetItem(s.upi_id or "-"))
                
                # Outstanding
                bal_item = QTableWidgetItem(f"₹{format_inr(s.outstanding_balance)}")
                if s.outstanding_balance > 0:
                    bal_item.setForeground(Qt.red)
                self.table.setItem(i, 7, bal_item)

        except Exception as e:
            print(f"Error loading suppliers: {e}")
        finally:
            session.close()

    def get_selected_supplier_id(self):
        selected = self.table.selectedItems()
        if not selected:
            return None
        return int(self.table.item(selected[0].row(), 0).text())

    def add_supplier(self):
        dlg = SupplierDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            self.refresh_data()

    def edit_supplier(self):
        supp_id = self.get_selected_supplier_id()
        if supp_id is None:
            QMessageBox.information(self, "No Selection", "Please select a supplier to edit.")
            return

        session = Session()
        try:
            supp = session.query(Supplier).get(supp_id)
            if supp:
                dlg = SupplierDialog(supplier=supp, parent=self)
                if dlg.exec() == QDialog.Accepted:
                    self.refresh_data()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not load supplier details: {e}")
        finally:
            session.close()

    def delete_supplier(self):
        supp_id = self.get_selected_supplier_id()
        if supp_id is None:
            QMessageBox.information(self, "No Selection", "Please select a supplier to delete.")
            return

        confirm = QMessageBox.question(
            self, "Confirm Delete", "Are you sure you want to delete this supplier?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm == QMessageBox.Yes:
            session = Session()
            try:
                from models import PurchaseMaster, PurchaseReturnMaster, Payment, PurchaseOrderMaster
                from database import record_audit_log
                supp = session.query(Supplier).get(supp_id)
                if supp:
                    pur_cnt = session.query(PurchaseMaster).filter_by(supplier_id=supp.id).count()
                    pr_cnt = session.query(PurchaseReturnMaster).filter_by(supplier_id=supp.id).count()
                    po_cnt = session.query(PurchaseOrderMaster).filter_by(supplier_id=supp.id).count()
                    pay_cnt = session.query(Payment).filter_by(party_type='supplier', party_id=supp.id).count()
                    if pur_cnt + pr_cnt + po_cnt + pay_cnt > 0 or abs(float(supp.outstanding_balance or 0.0)) > 0.01:
                        QMessageBox.warning(
                            self, "Cannot Delete Supplier",
                            f"Supplier '{supp.name}' has linked transactions (Purchases: {pur_cnt}, Returns: {pr_cnt}, POs: {po_cnt}, Payments: {pay_cnt}) or non-zero balance."
                        )
                        return
                    s_name = supp.name
                    session.delete(supp)
                    record_audit_log(session, "DELETE_SUPPLIER", "Supplier", entity_id=supp_id, summary=f"Deleted Supplier {s_name}")
                    session.commit()
                    self.refresh_data()
            except Exception as e:
                session.rollback()
                QMessageBox.critical(self, "Error", f"Could not delete supplier: {e}")
            finally:
                session.close()

    def view_ledger(self):
        supp_id = self.get_selected_supplier_id()
        if supp_id is None:
            QMessageBox.information(self, "No Selection", "Please select a supplier to view ledger.")
            return

        session = Session()
        try:
            supp = session.query(Supplier).get(supp_id)
            if supp:
                from ui.masters.ledger_dialog import LedgerBreakupDialog
                dlg = LedgerBreakupDialog(party_type='supplier', party_id=supp.id, party_name=supp.name, parent=self)
                dlg.exec()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not load supplier ledger: {e}")
        finally:
            session.close()
