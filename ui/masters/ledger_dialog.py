import datetime
import os
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                               QTableWidget, QTableWidgetItem, QHeaderView, QPushButton,
                               QFileDialog, QMessageBox)
from PySide6.QtCore import Qt
from database import Session, Setting
from models import Customer, Supplier, SalesMaster, PurchaseMaster, ServiceJob, Payment, SalesReturnMaster, PurchaseReturnMaster
from utils.pdf_generator import generate_ledger_pdf
from utils.formatters import format_inr


class LedgerBreakupDialog(QDialog):
    def __init__(self, party_type, party_id, party_name, parent=None):
        super().__init__(parent)
        self.party_type = party_type  # 'customer' or 'supplier'
        self.party_id = party_id
        self.party_name = party_name
        self.setWindowTitle(f"Ledger Statement - {party_name}")
        self.setMinimumSize(850, 500)
        self.init_ui()
        self.load_data()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        # Header Title
        title_lbl = QLabel(f"<b>Transaction History Ledger</b>")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #ffffff;")
        
        party_lbl = QLabel(f"Party: <b>{self.party_name}</b> ({self.party_type.capitalize()})")
        party_lbl.setStyleSheet("font-size: 13px; color: #94a3b8;")

        header_layout = QHBoxLayout()
        header_layout.addWidget(title_lbl)
        header_layout.addStretch()
        header_layout.addWidget(party_lbl)
        layout.addLayout(header_layout)

        # Table Widget
        self.table = QTableWidget()
        self.table.setColumnCount(6)
        
        if self.party_type == 'customer':
            self.table.setHorizontalHeaderLabels([
                "Date", "Ref / Invoice", "Description", "Debit (+) (₹)", "Credit (-) (₹)", "Balance (₹)"
            ])
        else:
            self.table.setHorizontalHeaderLabels([
                "Date", "Ref / Invoice", "Description", "Debit (-) (₹)", "Credit (+) (₹)", "Balance (₹)"
            ])

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        
        layout.addWidget(self.table)

        # Footer Layout with Total Outstanding
        footer_layout = QHBoxLayout()
        
        self.total_lbl = QLabel("Net Balance: ₹0.00")
        self.total_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #f59e0b;")
        footer_layout.addWidget(self.total_lbl)
        
        footer_layout.addStretch()
        
        self.print_btn = QPushButton("Print Statement")
        self.print_btn.setProperty("class", "btn-success")
        self.print_btn.setFixedWidth(140)
        self.print_btn.clicked.connect(self.print_statement)
        footer_layout.addWidget(self.print_btn)
        
        close_btn = QPushButton("Close")
        close_btn.setProperty("class", "btn-secondary")
        close_btn.setFixedWidth(100)
        close_btn.clicked.connect(self.accept)
        footer_layout.addWidget(close_btn)
        
        layout.addLayout(footer_layout)

    def load_data(self):
        session = Session()
        try:
            transactions = []

            if self.party_type == 'customer':
                customer = session.query(Customer).get(self.party_id)
                if not customer:
                    return

                # 1. Sales Invoices
                sales = session.query(SalesMaster).filter_by(customer_id=self.party_id).all()
                for s in sales:
                    transactions.append({
                        "date": s.date,
                        "ref": s.invoice_number,
                        "desc": "Sales Invoice Billing",
                        "debit": s.total_amount,
                        "credit": s.paid_amount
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
                payments = session.query(Payment).filter_by(party_type='customer', party_id=self.party_id).all()
                for p in payments:
                    desc_text = p.remarks or "Payment Collection"
                    if getattr(p, 'job_id', None):
                        j_rec = session.query(ServiceJob).get(p.job_id)
                        if j_rec:
                            desc_text = f"Payment for repair job {j_rec.job_number} ({j_rec.device_model})"
                            if p.remarks:
                                desc_text += f" - {p.remarks}"
                    elif p.sales_id:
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
                returns = session.query(SalesReturnMaster).filter_by(customer_id=self.party_id).all()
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

                self.table.setRowCount(len(transactions))
                self.transactions_data = []
                running_balance = 0.0
                for i, tx in enumerate(transactions):
                    running_balance += tx["debit"] - tx["credit"]
                    
                    self.transactions_data.append({
                        "date": tx["date"].strftime("%Y-%m-%d") if isinstance(tx["date"], (datetime.date, datetime.datetime)) else str(tx["date"]),
                        "ref": tx["ref"],
                        "desc": tx["desc"],
                        "debit": tx["debit"],
                        "credit": tx["credit"],
                        "balance": running_balance
                    })
                    
                    self.table.setItem(i, 0, QTableWidgetItem(tx["date"].strftime("%Y-%m-%d")))
                    self.table.setItem(i, 1, QTableWidgetItem(tx["ref"]))
                    self.table.setItem(i, 2, QTableWidgetItem(tx["desc"]))
                    
                    deb_item = QTableWidgetItem(format_inr(tx['debit'], symbol=True) if tx["debit"] > 0 else "-")
                    if tx["debit"] > 0:
                        deb_item.setForeground(Qt.red)
                    self.table.setItem(i, 3, deb_item)

                    cred_item = QTableWidgetItem(format_inr(tx['credit'], symbol=True) if tx["credit"] > 0 else "-")
                    if tx["credit"] > 0:
                        cred_item.setForeground(Qt.green)
                    self.table.setItem(i, 4, cred_item)

                    bal_item = QTableWidgetItem(format_inr(running_balance, symbol=True))
                    self.table.setItem(i, 5, bal_item)

                self.net_balance = running_balance
                self.total_lbl.setText(f"Net Outstanding Balance: {format_inr(running_balance, symbol=True)}")
                if running_balance > 0:
                    self.total_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #f59e0b;")
                else:
                    self.total_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #8fd53b;")

            else:
                supplier = session.query(Supplier).get(self.party_id)
                if not supplier:
                    return

                # 1. Purchase Bills
                purchases = session.query(PurchaseMaster).filter_by(supplier_id=self.party_id).all()
                for p in purchases:
                    transactions.append({
                        "date": p.date,
                        "ref": p.invoice_number,
                        "desc": "Purchase Bill Billing",
                        "debit": p.paid_amount,
                        "credit": p.total_amount
                    })

                # 2. Custom supplier payments (Payment Table)
                payments = session.query(Payment).filter_by(party_type='supplier', party_id=self.party_id).all()
                for p in payments:
                    desc_text = p.remarks or "Supplier Payment"
                    if p.purchase_id:
                        pur = session.query(PurchaseMaster).get(p.purchase_id)
                        if pur:
                            desc_text = f"Payment against bill {pur.invoice_number}"
                            if p.remarks:
                                desc_text += f" ({p.remarks})"
                    transactions.append({
                        "date": p.date,
                        "ref": f"Voucher #{p.id}",
                        "desc": desc_text,
                        "debit": p.amount,
                        "credit": 0.0
                    })

                # 3. Purchase Returns
                returns = session.query(PurchaseReturnMaster).filter_by(supplier_id=self.party_id).all()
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

                self.table.setRowCount(len(transactions))
                self.transactions_data = []
                running_balance = 0.0
                for i, tx in enumerate(transactions):
                    running_balance += tx["credit"] - tx["debit"]
                    
                    self.transactions_data.append({
                        "date": tx["date"].strftime("%Y-%m-%d") if isinstance(tx["date"], (datetime.date, datetime.datetime)) else str(tx["date"]),
                        "ref": tx["ref"],
                        "desc": tx["desc"],
                        "debit": tx["debit"],
                        "credit": tx["credit"],
                        "balance": running_balance
                    })
                    
                    self.table.setItem(i, 0, QTableWidgetItem(tx["date"].strftime("%Y-%m-%d")))
                    self.table.setItem(i, 1, QTableWidgetItem(tx["ref"]))
                    self.table.setItem(i, 2, QTableWidgetItem(tx["desc"]))
                    
                    deb_item = QTableWidgetItem(format_inr(tx['debit'], symbol=True) if tx["debit"] > 0 else "-")
                    if tx["debit"] > 0:
                        deb_item.setForeground(Qt.green)
                    self.table.setItem(i, 3, deb_item)

                    cred_item = QTableWidgetItem(format_inr(tx['credit'], symbol=True) if tx["credit"] > 0 else "-")
                    if tx["credit"] > 0:
                        cred_item.setForeground(Qt.red)
                    self.table.setItem(i, 4, cred_item)

                    bal_item = QTableWidgetItem(format_inr(running_balance, symbol=True))
                    self.table.setItem(i, 5, bal_item)

                self.net_balance = running_balance
                self.total_lbl.setText(f"Net Payable Balance: {format_inr(running_balance, symbol=True)}")
                if running_balance > 0:
                    self.total_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #ef4444;")
                else:
                    self.total_lbl.setStyleSheet("font-size: 14px; font-weight: bold; color: #8fd53b;")

        except Exception as e:
            print(f"Error loading ledger breakup dialog: {e}")
        finally:
            session.close()

    def print_statement(self):
        if not hasattr(self, 'transactions_data') or not self.transactions_data:
            QMessageBox.warning(self, "No Data", "There are no transactions to print.")
            return

        session = Session()
        try:
            # Retrieve Settings details for PDF Header
            def _sget_ld(k, d="N/A"):
                r = session.query(Setting).filter_by(key=k).first()
                return r.value if r and r.value is not None else d
            s_name = _sget_ld('shop_name', 'Shop')
            s_contact = _sget_ld('shop_contact')
            s_address = _sget_ld('shop_address')
            s_gst = _sget_ld('shop_gst')

            # Retrieve Party Details
            party_mobile = "N/A"
            party_address = "N/A"
            if self.party_type == 'customer':
                customer = session.query(Customer).get(self.party_id)
                if customer:
                    party_mobile = customer.mobile or "N/A"
                    party_address = customer.address or "N/A"
            else:
                supplier = session.query(Supplier).get(self.party_id)
                if supplier:
                    party_mobile = supplier.mobile or "N/A"
                    party_address = supplier.address or "N/A"

            # Prepare PDF Ledger data
            ledger_data = {
                "shop_name": s_name,
                "shop_contact": s_contact,
                "shop_address": s_address,
                "shop_gst": s_gst,
                "date": datetime.date.today().strftime("%Y-%m-%d"),
                "party_type": self.party_type,
                "party_name": self.party_name,
                "party_mobile": party_mobile,
                "party_address": party_address,
                "transactions": self.transactions_data,
                "net_balance": self.net_balance,
                "balance_label": "Net Outstanding Balance" if self.party_type == 'customer' else "Net Payable Balance"
            }

            # Generate PDF directly in active company statements dir
            from database import get_company_statements_dir
            stmt_dir = get_company_statements_dir()
            os.makedirs(stmt_dir, exist_ok=True)
            clean_name = "".join(c for c in self.party_name if c.isalnum() or c in (' ', '_', '-')).strip().replace(' ', '_')
            file_path = os.path.abspath(os.path.join(stmt_dir, f"{clean_name}_ledger.pdf"))

            # Generate PDF
            generate_ledger_pdf(ledger_data, file_path)

            # Auto-open PDF on Windows
            try:
                os.startfile(file_path)
            except Exception as e:
                print(f"Could not auto-open PDF: {e}")

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to generate statement: {e}")
        finally:
            session.close()

