import datetime
import json
from sqlalchemy.orm import declarative_base, relationship, validates
from sqlalchemy import Column, Integer, String, Float, ForeignKey, DateTime, Date, Text, Boolean, UniqueConstraint

Base = declarative_base()

class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    username = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    full_name = Column(String, nullable=True)
    role = Column(String, default='Standard User')  # Administrator, Standard User
    is_active = Column(Boolean, default=True)
    last_login = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)
    permissions = Column(Text, nullable=True)  # JSON string storing module permissions

    def get_permissions(self):
        if not self.permissions:
            return {}
        try:
            return json.loads(self.permissions)
        except Exception:
            return {}

    def set_permissions(self, perm_dict):
        self.permissions = json.dumps(perm_dict)

class Customer(Base):
    __tablename__ = 'customers'
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    mobile = Column(String, nullable=False)
    address = Column(Text)
    gst = Column(String, nullable=True)
    pan = Column(String, nullable=True)
    outstanding_balance = Column(Float, default=0.0)
    credit_limit = Column(Float, default=0.0)  # 0.0 = unlimited
    credit_days = Column(Integer, default=0)   # 0 = default due terms
    
    sales = relationship("SalesMaster", back_populates="customer")

class Supplier(Base):
    __tablename__ = 'suppliers'
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    mobile = Column(String, nullable=False)
    address = Column(Text)
    bank_name = Column(String, nullable=True)
    account_number = Column(String, nullable=True)
    ifsc_code = Column(String, nullable=True)
    upi_id = Column(String, nullable=True)
    outstanding_balance = Column(Float, default=0.0)
    gst = Column(String, nullable=True)
    pan = Column(String, nullable=True)
    credit_days = Column(Integer, default=0)
    
    purchases = relationship("PurchaseMaster", back_populates="supplier")

class Product(Base):
    __tablename__ = 'products'
    id = Column(Integer, primary_key=True)
    product_code = Column(String, unique=True, nullable=True)
    hsn_code = Column(String, nullable=True)
    name = Column(String, nullable=False)
    category = Column(String, nullable=True, default='General')
    brand = Column(String, nullable=True, default='')  # Stores Brand / Model
    model = Column(String, nullable=True, default='')
    imei = Column(String, unique=True, nullable=True)
    purchase_price = Column(Float, default=0.0)
    selling_price = Column(Float, default=0.0)
    stock_qty = Column(Float, default=0.0)
    low_stock_limit = Column(Integer, default=5)
    max_stock_limit = Column(Integer, default=0)
    reorder_qty = Column(Integer, default=0)
    gst_rate = Column(Float, default=18.0)
    barcode = Column(String, nullable=True)
    is_service = Column(Boolean, default=False)
    sac_code = Column(String, nullable=True)
    unit = Column(String, nullable=True, default='Pcs')
    sub_unit = Column(String, nullable=True)
    unit_conversion_qty = Column(Float, nullable=True)

    @validates('stock_qty')
    def validate_stock_qty(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Product stock quantity cannot be negative ({value}).")
        return value

    @validates('purchase_price', 'selling_price', 'low_stock_limit')
    def validate_product_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Product {key} cannot be negative ({value}).")
        return value

    @property
    def cost_price(self):
        return self.purchase_price or 0.0

    @property
    def brand_model(self):
        if self.brand and self.model and self.brand != self.model:
            return f"{self.brand} {self.model}".strip()
        return (self.brand or self.model or "").strip()

    godown_stocks = relationship("GodownStock", back_populates="product", cascade="all, delete-orphan")

class Godown(Base):
    __tablename__ = 'godowns'
    id = Column(Integer, primary_key=True)
    code = Column(String, unique=True, nullable=False)
    name = Column(String, nullable=False)
    location = Column(Text, nullable=True)
    contact_person = Column(String, nullable=True)
    contact_phone = Column(String, nullable=True)
    is_default = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    stocks = relationship("GodownStock", back_populates="godown", cascade="all, delete-orphan")

class GodownStock(Base):
    __tablename__ = 'godown_stocks'
    id = Column(Integer, primary_key=True)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    stock_qty = Column(Float, default=0.0)
    updated_at = Column(DateTime, default=datetime.datetime.now, onupdate=datetime.datetime.now)

    __table_args__ = (
        UniqueConstraint('godown_id', 'product_id', name='uq_godown_product'),
    )

    godown = relationship("Godown", back_populates="stocks")
    product = relationship("Product", back_populates="godown_stocks")

    @validates('stock_qty')
    def validate_godown_stock_qty(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Godown stock quantity cannot be negative ({value}).")
        return value

class GodownTransfer(Base):
    __tablename__ = 'godown_transfers'
    id = Column(Integer, primary_key=True)
    transfer_number = Column(String, unique=True, nullable=False)
    date = Column(Date, default=datetime.date.today)
    from_godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    to_godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    total_items = Column(Integer, default=0)
    total_qty = Column(Float, default=0.0)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    from_godown = relationship("Godown", foreign_keys=[from_godown_id])
    to_godown = relationship("Godown", foreign_keys=[to_godown_id])
    items = relationship("GodownTransferItem", back_populates="transfer", cascade="all, delete-orphan")

    @property
    def from_name(self):
        return f"{self.from_godown.name} ({self.from_godown.code})" if self.from_godown else "Main Shop"

    @property
    def to_name(self):
        return f"{self.to_godown.name} ({self.to_godown.code})" if self.to_godown else "Main Shop"

class GodownTransferItem(Base):
    __tablename__ = 'godown_transfer_items'
    id = Column(Integer, primary_key=True)
    transfer_id = Column(Integer, ForeignKey('godown_transfers.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    qty = Column(Float, default=1.0)
    base_qty = Column(Float, nullable=True)
    unit = Column(String, nullable=True, default='Pcs')

    transfer = relationship("GodownTransfer", back_populates="items")
    product = relationship("Product")

    @validates('qty')
    def validate_transfer_item_qty(self, key, value):
        if value is not None and value <= 0:
            raise ValueError(f"Transfer quantity must be greater than zero ({value}).")
        return value

class BankAccount(Base):
    __tablename__ = 'bank_accounts'
    id = Column(Integer, primary_key=True)
    bank_name = Column(String, nullable=False)
    account_name = Column(String, nullable=False)
    account_number = Column(String, nullable=True)
    account_type = Column(String, default='Current')
    balance = Column(Float, default=0.0)

class PurchaseMaster(Base):
    __tablename__ = 'purchase_master'
    id = Column(Integer, primary_key=True)
    invoice_number = Column(String, unique=True, nullable=False)
    date = Column(Date, default=datetime.date.today)
    supplier_id = Column(Integer, ForeignKey('suppliers.id'), nullable=False)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    total_amount = Column(Float, default=0.0)
    paid_amount = Column(Float, default=0.0)
    balance_payable = Column(Float, default=0.0)
    gst_enabled = Column(Boolean, default=False)
    gst_type = Column(String, default="CGST+SGST")
    tax_mode = Column(String, default="exclusive")
    taxable_amount = Column(Float, default=0.0)
    total_cgst = Column(Float, default=0.0)
    total_sgst = Column(Float, default=0.0)
    total_igst = Column(Float, default=0.0)
    total_gst = Column(Float, default=0.0)
    discount_amount = Column(Float, default=0.0)
    freight_charges = Column(Float, default=0.0)
    round_off = Column(Float, default=0.0)
    
    supplier = relationship("Supplier", back_populates="purchases")
    godown = relationship("Godown")
    items = relationship("PurchaseItem", back_populates="purchase", cascade="all, delete-orphan")

    @validates('total_amount', 'paid_amount', 'balance_payable', 'taxable_amount', 'total_cgst', 'total_sgst', 'total_igst', 'total_gst')
    def validate_purchase_master_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Purchase {key} cannot be negative ({value}).")
        return value

class PurchaseItem(Base):
    __tablename__ = 'purchase_items'
    id = Column(Integer, primary_key=True)
    purchase_id = Column(Integer, ForeignKey('purchase_master.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    qty = Column(Float, default=1.0)
    base_qty = Column(Float, nullable=True)
    rate = Column(Float, default=0.0)
    unit = Column(String, nullable=True, default='Pcs')
    gst_rate = Column(Float, default=0.0)
    cgst_amount = Column(Float, default=0.0)
    sgst_amount = Column(Float, default=0.0)
    igst_amount = Column(Float, default=0.0)
    tax_amount = Column(Float, default=0.0)
    taxable_value = Column(Float, default=0.0)
    
    purchase = relationship("PurchaseMaster", back_populates="items")
    product = relationship("Product")

    @validates('qty')
    def validate_purchase_item_qty(self, key, value):
        if value is not None and value <= 0:
            raise ValueError(f"Purchase item quantity must be greater than zero ({value}).")
        return value

    @validates('rate', 'gst_rate', 'cgst_amount', 'sgst_amount', 'igst_amount', 'tax_amount', 'taxable_value')
    def validate_purchase_item_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Purchase item {key} cannot be negative ({value}).")
        return value

class SalesMaster(Base):
    __tablename__ = 'sales_master'
    id = Column(Integer, primary_key=True)
    invoice_number = Column(String, unique=True, nullable=False)
    date = Column(Date, default=datetime.date.today)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    total_amount = Column(Float, default=0.0)
    paid_amount = Column(Float, default=0.0)
    balance_receivable = Column(Float, default=0.0)
    gst_enabled = Column(Boolean, default=False)
    gst_type = Column(String, default="CGST+SGST")
    tax_mode = Column(String, default="inclusive")
    taxable_amount = Column(Float, default=0.0)
    total_cgst = Column(Float, default=0.0)
    total_sgst = Column(Float, default=0.0)
    total_igst = Column(Float, default=0.0)
    total_gst = Column(Float, default=0.0)
    invoice_discount = Column(Float, default=0.0)
    status = Column(String, default="Active")
    round_off = Column(Float, default=0.0)
    delivery_note = Column(String, nullable=True)
    payment_terms = Column(String, nullable=True)
    reference_no = Column(String, nullable=True)
    other_references = Column(String, nullable=True)
    buyer_order_no = Column(String, nullable=True)
    buyer_order_date = Column(String, nullable=True)
    dispatch_doc_no = Column(String, nullable=True)
    delivery_note_date = Column(String, nullable=True)
    dispatched_through = Column(String, nullable=True)
    destination = Column(String, nullable=True)
    terms_of_delivery = Column(Text, nullable=True)
    place_of_supply = Column(String, nullable=True)
    
    customer = relationship("Customer", back_populates="sales")
    godown = relationship("Godown")
    items = relationship("SalesItem", back_populates="sales", cascade="all, delete-orphan")

    @validates('total_amount', 'paid_amount', 'balance_receivable', 'taxable_amount', 'total_cgst', 'total_sgst', 'total_igst', 'total_gst')
    def validate_sales_master_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Sales {key} cannot be negative ({value}).")
        return value

class SalesItem(Base):
    __tablename__ = 'sales_items'
    id = Column(Integer, primary_key=True)
    sales_id = Column(Integer, ForeignKey('sales_master.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    qty = Column(Float, default=1.0)
    base_qty = Column(Float, nullable=True)
    rate = Column(Float, default=0.0)
    discount = Column(Float, default=0.0)
    unit = Column(String, nullable=True, default='Pcs')
    hsn_code = Column(String, nullable=True)
    serial_no = Column(String, nullable=True)
    gst_rate = Column(Float, default=0.0)
    cgst_amount = Column(Float, default=0.0)
    sgst_amount = Column(Float, default=0.0)
    igst_amount = Column(Float, default=0.0)
    tax_amount = Column(Float, default=0.0)
    taxable_value = Column(Float, default=0.0)
    
    sales = relationship("SalesMaster", back_populates="items")
    product = relationship("Product")

    @validates('qty')
    def validate_sales_item_qty(self, key, value):
        if value is not None and value <= 0:
            raise ValueError(f"Sales item quantity must be greater than zero ({value}).")
        return value

    @validates('rate', 'discount', 'gst_rate', 'cgst_amount', 'sgst_amount', 'igst_amount', 'tax_amount', 'taxable_value')
    def validate_sales_item_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Sales item {key} cannot be negative ({value}).")
        return value

class ServiceJob(Base):
    __tablename__ = 'service_jobs'
    id = Column(Integer, primary_key=True)
    job_number = Column(String, unique=True, nullable=False)
    customer_name = Column(String, nullable=False)
    mobile = Column(String, nullable=False)
    device_model = Column(String, nullable=False)
    imei = Column(String, nullable=True)
    complaint = Column(Text)
    technician = Column(String)
    status = Column(String, default='Received')  # Received, Under Repair, Ready, Delivered
    service_charge = Column(Float, default=0.0)
    estimate_amount = Column(Float, default=0.0)
    advance_payment = Column(Float, default=0.0)
    total_amount = Column(Float, default=0.0)
    paid_amount = Column(Float, default=0.0)
    balance = Column(Float, default=0.0)
    gst_enabled = Column(Boolean, default=False)
    gst_rate = Column(Float, default=0.0)
    sac_code = Column(String, nullable=True)
    taxable_amount = Column(Float, default=0.0)
    total_gst = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.datetime.now)

    # Onsite Installation & Field Service Attributes
    job_type = Column(String, default='In-Shop Repair')  # 'In-Shop Repair', 'Onsite Installation / Service'
    customer_address = Column(Text, nullable=True)       # Installation / onsite location

    # Technician Employment & Contractor Payout Attributes
    technician_type = Column(String, default='Monthly Staff')  # 'Monthly Staff', 'Contract Labour'
    contractor_cost = Column(Float, default=0.0)               # Labor payout to contract engineer / mechanic
    contractor_paid = Column(Boolean, default=False)           # Payout status
    contractor_payment_mode = Column(String, default='Cash')   # 'Cash', 'Bank'
    contractor_bank_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=True)
    contractor_expense_id = Column(Integer, ForeignKey('expenses.id'), nullable=True)
    
    parts = relationship("ServicePart", back_populates="job", cascade="all, delete-orphan")
    status_history = relationship("ServiceJobStatusHistory", back_populates="job", cascade="all, delete-orphan")
    payments = relationship("Payment", back_populates="job", cascade="all, delete-orphan")
    contractor_expense = relationship("Expense", foreign_keys=[contractor_expense_id])
    contractor_bank = relationship("BankAccount", foreign_keys=[contractor_bank_id])

    @validates('service_charge', 'estimate_amount', 'advance_payment', 'total_amount', 'paid_amount', 'balance', 'contractor_cost')
    def validate_service_job_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Service job {key} cannot be negative ({value}).")
        return value

class ServiceJobStatusHistory(Base):
    __tablename__ = 'service_job_status_history'
    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey('service_jobs.id'), nullable=False)
    status = Column(String, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.now)
    
    job = relationship("ServiceJob", back_populates="status_history")

class ServicePart(Base):
    __tablename__ = 'service_parts'
    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey('service_jobs.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=True)
    part_name = Column(String, nullable=False)
    qty = Column(Integer, default=1)
    cost = Column(Float, default=0.0)
    
    job = relationship("ServiceJob", back_populates="parts")
    product = relationship("Product")

    @validates('qty')
    def validate_service_part_qty(self, key, value):
        if value is not None and value <= 0:
            raise ValueError(f"Service part quantity must be greater than zero ({value}).")
        return value

    @validates('cost')
    def validate_service_part_cost(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Service part cost cannot be negative ({value}).")
        return value

class Payment(Base):
    __tablename__ = 'payments'
    id = Column(Integer, primary_key=True)
    date = Column(Date, default=datetime.date.today)
    party_type = Column(String, nullable=False)  # customer, supplier
    party_id = Column(Integer, nullable=False)  # customer_id or supplier_id
    amount = Column(Float, default=0.0)
    payment_mode = Column(String, nullable=False)  # Cash, Bank
    bank_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=True)
    purchase_id = Column(Integer, ForeignKey('purchase_master.id'), nullable=True)
    sales_id = Column(Integer, ForeignKey('sales_master.id'), nullable=True)
    job_id = Column(Integer, ForeignKey('service_jobs.id'), nullable=True)
    remarks = Column(Text)
    
    bank_account = relationship("BankAccount")
    purchase = relationship("PurchaseMaster")
    sales = relationship("SalesMaster")
    job = relationship("ServiceJob", back_populates="payments")

    @validates('amount')
    def validate_payment_amount(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Payment amount cannot be negative ({value}).")
        return value

class CashTransaction(Base):
    __tablename__ = 'cash_transactions'
    id = Column(Integer, primary_key=True)
    date = Column(Date, default=datetime.date.today)
    transaction_type = Column(String, nullable=False)  # in, out
    amount = Column(Float, default=0.0)
    source_type = Column(String, nullable=False)  # sale, purchase, service, payment, direct
    source_id = Column(Integer, nullable=True)
    description = Column(Text)

    @validates('amount')
    def validate_cash_amount(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Cash transaction amount cannot be negative ({value}).")
        return value

class BankTransaction(Base):
    __tablename__ = 'bank_transactions'
    id = Column(Integer, primary_key=True)
    date = Column(Date, default=datetime.date.today)
    transaction_type = Column(String, nullable=False)  # deposit, withdrawal
    account_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=False)
    amount = Column(Float, default=0.0)
    source_type = Column(String, nullable=False)  # sale, purchase, service, payment, direct
    source_id = Column(Integer, nullable=True)
    description = Column(Text)
    is_reconciled = Column(Boolean, default=False)
    cleared_date = Column(Date, nullable=True)
    bank_ref = Column(String, nullable=True)
    
    bank_account = relationship("BankAccount")

    @validates('amount')
    def validate_bank_amount(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Bank transaction amount cannot be negative ({value}).")
        return value

class Setting(Base):
    __tablename__ = 'settings'
    id = Column(Integer, primary_key=True)
    key = Column(String, unique=True, nullable=False)
    value = Column(String, nullable=False)

class Category(Base):
    __tablename__ = 'categories'
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    description = Column(String, nullable=True)

class Brand(Base):
    __tablename__ = 'brands'
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    description = Column(String, nullable=True)

class Unit(Base):
    __tablename__ = 'units'
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    description = Column(String, nullable=True)
    has_sub_unit = Column(Boolean, default=False)
    sub_unit_id = Column(Integer, ForeignKey('units.id'), nullable=True)
    sub_unit_name = Column(String, nullable=True)
    conversion_rate = Column(Float, default=1.0)

    sub_unit = relationship("Unit", remote_side=[id], foreign_keys=[sub_unit_id])

    @property
    def conversion_rule_display(self):
        if self.has_sub_unit and self.sub_unit_name and self.conversion_rate and self.conversion_rate > 0:
            rate_str = f"{self.conversion_rate:g}"
            return f"1 {self.name} = {rate_str} {self.sub_unit_name}"
        return "-"

    @validates('conversion_rate')
    def validate_conversion_rate(self, key, value):
        if value is not None and value <= 0:
            raise ValueError(f"Unit conversion quantity must be greater than zero ({value}).")
        return value

class ProductModel(Base):
    __tablename__ = 'models'
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    brand_id = Column(Integer, ForeignKey('brands.id'), nullable=True)
    brand_name = Column(String, nullable=True)

    brand = relationship("Brand")

# Alias for backward compatibility and convenience
Model = ProductModel

class FundTransfer(Base):
    __tablename__ = 'fund_transfers'
    id = Column(Integer, primary_key=True)
    date = Column(Date, default=datetime.date.today)
    from_type = Column(String, nullable=False)  # 'cash' or 'bank'
    from_account_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=True)
    to_type = Column(String, nullable=False)    # 'cash' or 'bank'
    to_account_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=True)
    amount = Column(Float, default=0.0)
    remarks = Column(Text)
    
    from_account = relationship("BankAccount", foreign_keys=[from_account_id])
    to_account = relationship("BankAccount", foreign_keys=[to_account_id])

    @validates('amount')
    def validate_transfer_amount(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Fund transfer amount cannot be negative ({value}).")
        return value

class DirectTransaction(Base):
    __tablename__ = 'direct_transactions'
    id = Column(Integer, primary_key=True)
    date = Column(Date, default=datetime.date.today)
    transaction_type = Column(String, nullable=False) # 'deposit' or 'withdrawal'
    account_type = Column(String, nullable=False)     # 'cash' or 'bank'
    bank_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=True)
    amount = Column(Float, default=0.0)
    description = Column(Text)
    
    bank_account = relationship("BankAccount")

    @validates('amount')
    def validate_direct_amount(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Direct transaction amount cannot be negative ({value}).")
        return value

class MoneyTransfer(Base):
    __tablename__ = 'money_transfers'
    id = Column(Integer, primary_key=True)
    transaction_number = Column(String, unique=True, nullable=False)
    date = Column(Date, default=datetime.date.today)
    customer_name = Column(String, nullable=False)
    beneficiary_name = Column(String, nullable=False)
    transfer_type = Column(String, nullable=False) # 'UPI' or 'Bank Transfer'
    
    # UPI fields
    upi_id = Column(String, nullable=True)
    
    # Bank Transfer fields
    bank_account_number = Column(String, nullable=True)
    ifsc_code = Column(String, nullable=True)
    
    amount = Column(Float, default=0.0)
    service_charge = Column(Float, default=0.0)
    total_amount = Column(Float, default=0.0)
    deadline_date = Column(Date, nullable=False)
    remarks = Column(Text, nullable=True)
    status = Column(String, default='Pending') # 'Pending', 'Completed'
    
    payment_mode = Column(String, nullable=False) # 'Cash' or 'Bank'
    payment_bank_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=True)
    payout_mode = Column(String, nullable=False) # 'Cash' or 'Bank'
    payout_bank_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=True)
    
    payment_bank = relationship("BankAccount", foreign_keys=[payment_bank_id])
    payout_bank = relationship("BankAccount", foreign_keys=[payout_bank_id])

    @validates('amount', 'service_charge', 'total_amount')
    def validate_money_transfer_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Money transfer {key} cannot be negative ({value}).")
        return value


class SalesReturnMaster(Base):
    __tablename__ = 'sales_return_master'
    id = Column(Integer, primary_key=True)
    return_number = Column(String, unique=True, nullable=False)
    date = Column(Date, default=datetime.date.today)
    sales_id = Column(Integer, ForeignKey('sales_master.id'), nullable=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    total_amount = Column(Float, default=0.0)
    refund_amount = Column(Float, default=0.0)
    balance_deducted = Column(Float, default=0.0)
    gst_enabled = Column(Boolean, default=False)
    gst_type = Column(String, default="CGST+SGST")
    taxable_amount = Column(Float, default=0.0)
    total_cgst = Column(Float, default=0.0)
    total_sgst = Column(Float, default=0.0)
    total_igst = Column(Float, default=0.0)
    total_gst = Column(Float, default=0.0)
    
    customer = relationship("Customer")
    sales = relationship("SalesMaster")
    godown = relationship("Godown")
    items = relationship("SalesReturnItem", back_populates="sales_return", cascade="all, delete-orphan")

    @validates('total_amount', 'refund_amount', 'balance_deducted')
    def validate_sales_return_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Sales return {key} cannot be negative ({value}).")
        return value


class SalesReturnItem(Base):
    __tablename__ = 'sales_return_items'
    id = Column(Integer, primary_key=True)
    sales_return_id = Column(Integer, ForeignKey('sales_return_master.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    qty = Column(Float, default=1.0)
    base_qty = Column(Float, nullable=True)
    rate = Column(Float, default=0.0)
    unit = Column(String, nullable=True, default='Pcs')
    hsn_code = Column(String, nullable=True)
    serial_no = Column(String, nullable=True)
    gst_rate = Column(Float, default=0.0)
    cgst_amount = Column(Float, default=0.0)
    sgst_amount = Column(Float, default=0.0)
    igst_amount = Column(Float, default=0.0)
    tax_amount = Column(Float, default=0.0)
    taxable_value = Column(Float, default=0.0)
    
    sales_return = relationship("SalesReturnMaster", back_populates="items")
    product = relationship("Product")

    @validates('qty')
    def validate_sales_return_qty(self, key, value):
        if value is not None and value <= 0:
            raise ValueError(f"Sales return item quantity must be greater than zero ({value}).")
        return value

    @validates('rate', 'gst_rate', 'cgst_amount', 'sgst_amount', 'igst_amount', 'tax_amount', 'taxable_value')
    def validate_sales_return_item_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Sales return item {key} cannot be negative ({value}).")
        return value


class PurchaseReturnMaster(Base):
    __tablename__ = 'purchase_return_master'
    id = Column(Integer, primary_key=True)
    return_number = Column(String, unique=True, nullable=False)
    date = Column(Date, default=datetime.date.today)
    purchase_id = Column(Integer, ForeignKey('purchase_master.id'), nullable=True)
    supplier_id = Column(Integer, ForeignKey('suppliers.id'), nullable=False)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    total_amount = Column(Float, default=0.0)
    refund_received = Column(Float, default=0.0)
    balance_deducted = Column(Float, default=0.0)
    gst_enabled = Column(Boolean, default=False)
    gst_type = Column(String, default="CGST+SGST")
    taxable_amount = Column(Float, default=0.0)
    total_cgst = Column(Float, default=0.0)
    total_sgst = Column(Float, default=0.0)
    total_igst = Column(Float, default=0.0)
    total_gst = Column(Float, default=0.0)
    
    supplier = relationship("Supplier")
    purchase = relationship("PurchaseMaster")
    godown = relationship("Godown")
    items = relationship("PurchaseReturnItem", back_populates="purchase_return", cascade="all, delete-orphan")

    @validates('total_amount', 'refund_received', 'balance_deducted')
    def validate_purchase_return_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Purchase return {key} cannot be negative ({value}).")
        return value


class PurchaseReturnItem(Base):
    __tablename__ = 'purchase_return_items'
    id = Column(Integer, primary_key=True)
    purchase_return_id = Column(Integer, ForeignKey('purchase_return_master.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    qty = Column(Float, default=1.0)
    base_qty = Column(Float, nullable=True)
    rate = Column(Float, default=0.0)
    unit = Column(String, nullable=True, default='Pcs')
    hsn_code = Column(String, nullable=True)
    serial_no = Column(String, nullable=True)
    gst_rate = Column(Float, default=0.0)
    cgst_amount = Column(Float, default=0.0)
    sgst_amount = Column(Float, default=0.0)
    igst_amount = Column(Float, default=0.0)
    tax_amount = Column(Float, default=0.0)
    taxable_value = Column(Float, default=0.0)
    
    purchase_return = relationship("PurchaseReturnMaster", back_populates="items")
    product = relationship("Product")

    @validates('qty')
    def validate_purchase_return_qty(self, key, value):
        if value is not None and value <= 0:
            raise ValueError(f"Purchase return item quantity must be greater than zero ({value}).")
        return value

    @validates('rate', 'gst_rate', 'cgst_amount', 'sgst_amount', 'igst_amount', 'tax_amount', 'taxable_value')
    def validate_purchase_return_item_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Purchase return item {key} cannot be negative ({value}).")
        return value


class ExpenseCategory(Base):
    __tablename__ = 'expense_categories'
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    expenses = relationship("Expense", back_populates="category")


class Expense(Base):
    __tablename__ = 'expenses'
    id = Column(Integer, primary_key=True)
    voucher_number = Column(String, unique=True, nullable=False)
    date = Column(Date, default=datetime.date.today)
    category_id = Column(Integer, ForeignKey('expense_categories.id'), nullable=False)
    amount = Column(Float, default=0.0)
    payment_mode = Column(String, default='Cash')  # 'Cash', 'Bank'
    bank_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=True)
    payee = Column(String, nullable=True)          # Paid To / Vendor
    reference_no = Column(String, nullable=True)   # Invoice / Receipt / Txn #
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    category = relationship("ExpenseCategory", back_populates="expenses")
    bank_account = relationship("BankAccount")

    @validates('amount')
    def validate_expense_amount(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Expense amount cannot be negative ({value}).")
        return value


class Staff(Base):
    __tablename__ = 'staff'
    id = Column(Integer, primary_key=True)
    staff_code = Column(String, unique=True, nullable=False)
    name = Column(String, nullable=False)
    mobile = Column(String, nullable=False)
    email = Column(String, nullable=True)
    designation = Column(String, default='Salesperson')  # Technician, Salesperson, Cashier, Manager, Helper
    salary_type = Column(String, default='Monthly')      # Monthly, Daily, Weekly
    base_salary = Column(Float, default=0.0)
    joining_date = Column(Date, default=datetime.date.today)
    address = Column(Text, nullable=True)
    id_proof_type = Column(String, nullable=True)        # Aadhaar, Voter ID, PAN, Driving License
    id_proof_number = Column(String, nullable=True)
    status = Column(String, default='Active')            # Active, Inactive, Resigned
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    attendances = relationship("StaffAttendance", back_populates="staff", cascade="all, delete-orphan")
    salary_payments = relationship("StaffSalaryPayment", back_populates="staff", cascade="all, delete-orphan")


class StaffAttendance(Base):
    __tablename__ = 'staff_attendance'
    id = Column(Integer, primary_key=True)
    staff_id = Column(Integer, ForeignKey('staff.id'), nullable=False)
    date = Column(Date, default=datetime.date.today)
    status = Column(String, default='Present')           # Present, Absent, Half Day, Leave
    in_time = Column(String, nullable=True)              # e.g. 09:30 AM
    out_time = Column(String, nullable=True)             # e.g. 08:30 PM
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    staff = relationship("Staff", back_populates="attendances")


class StaffSalaryPayment(Base):
    __tablename__ = 'staff_salary_payments'
    id = Column(Integer, primary_key=True)
    payment_number = Column(String, unique=True, nullable=False)
    staff_id = Column(Integer, ForeignKey('staff.id'), nullable=False)
    date = Column(Date, default=datetime.date.today)
    payment_type = Column(String, default='Salary')      # Salary, Advance, Bonus, Incentive
    for_month = Column(String, nullable=False)           # e.g. 2026-11
    amount = Column(Float, default=0.0)                 # Gross Amount
    deductions = Column(Float, default=0.0)             # Advance / Other Deductions
    net_paid = Column(Float, default=0.0)               # Net Amount Paid
    payment_mode = Column(String, default='Cash')       # Cash, Bank
    bank_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    staff = relationship("Staff", back_populates="salary_payments")
    bank_account = relationship("BankAccount")

    @validates('amount', 'deductions', 'net_paid')
    def validate_salary_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Salary payment {key} cannot be negative ({value}).")
        return value

class ExistingStockMaster(Base):
    __tablename__ = 'existing_stock_master'
    id = Column(Integer, primary_key=True)
    entry_number = Column(String, unique=True, nullable=False)
    date = Column(Date, default=datetime.date.today)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    notes = Column(Text, nullable=True)
    total_items = Column(Integer, default=0)
    total_qty = Column(Float, default=0.0)
    total_value = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.datetime.now)

    godown = relationship("Godown")
    items = relationship("ExistingStockItem", back_populates="master", cascade="all, delete-orphan")

    @validates('total_items', 'total_qty', 'total_value')
    def validate_existing_stock_master(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Existing stock master {key} cannot be negative ({value}).")
        return value


class ExistingStockItem(Base):
    __tablename__ = 'existing_stock_items'
    id = Column(Integer, primary_key=True)
    master_id = Column(Integer, ForeignKey('existing_stock_master.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    qty = Column(Float, default=1.0)
    base_qty = Column(Float, nullable=True)
    rate = Column(Float, default=0.0)
    selling_price = Column(Float, default=0.0)
    unit = Column(String, nullable=True, default='Pcs')
    total_amount = Column(Float, default=0.0)

    master = relationship("ExistingStockMaster", back_populates="items")
    product = relationship("Product")

    @validates('qty')
    def validate_existing_stock_qty(self, key, value):
        if value is not None and value <= 0:
            raise ValueError(f"Existing stock item quantity must be greater than zero ({value}).")
        return value

    @validates('rate', 'selling_price', 'total_amount')
    def validate_existing_stock_item_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Existing stock item {key} cannot be negative ({value}).")
        return value


class PurchaseOrderMaster(Base):
    __tablename__ = 'purchase_order_master'
    id = Column(Integer, primary_key=True)
    po_number = Column(String, unique=True, nullable=False, index=True)
    date = Column(Date, default=datetime.date.today)
    expected_date = Column(Date, nullable=True)
    supplier_id = Column(Integer, ForeignKey('suppliers.id'), nullable=True)
    supplier_name = Column(String, nullable=True)
    supplier_mobile = Column(String, nullable=True)
    supplier_address = Column(Text, nullable=True)
    supplier_gst = Column(String, nullable=True)
    total_items = Column(Integer, default=0)
    total_qty = Column(Float, default=0.0)
    total_amount = Column(Float, default=0.0)
    status = Column(String, default="Pending")  # Pending, Ordered, Approved, Completed, Cancelled
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    supplier = relationship("Supplier")
    items = relationship("PurchaseOrderItem", back_populates="purchase_order", cascade="all, delete-orphan")

    @validates('total_items', 'total_qty', 'total_amount')
    def validate_po_master(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Purchase order master {key} cannot be negative ({value}).")
        return value


class PurchaseOrderItem(Base):
    __tablename__ = 'purchase_order_items'
    id = Column(Integer, primary_key=True)
    po_id = Column(Integer, ForeignKey('purchase_order_master.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=True)
    product_code = Column(String, nullable=True)
    item_name = Column(String, nullable=False)
    brand_model = Column(String, nullable=True)
    unit = Column(String, nullable=True, default='Pcs')
    current_stock = Column(Float, default=0.0)
    low_limit = Column(Integer, default=0)
    qty = Column(Float, default=1.0)
    base_qty = Column(Float, nullable=True)
    rate = Column(Float, default=0.0)
    total_amount = Column(Float, default=0.0)

    purchase_order = relationship("PurchaseOrderMaster", back_populates="items")
    product = relationship("Product")

    @validates('qty')
    def validate_po_item_qty(self, key, value):
        if value is not None and value <= 0:
            raise ValueError(f"Purchase order item quantity must be greater than zero ({value}).")
        return value

    @validates('rate', 'total_amount')
    def validate_po_item_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Purchase order item {key} cannot be negative ({value}).")
        return value


# ==============================================================================
# ENTERPRISE ACCOUNTING, AUDIT, SERIAL TRACKING, STOCK ADJUSTMENT & QUOTATIONS
# ==============================================================================

class Account(Base):
    __tablename__ = 'accounts'
    id = Column(Integer, primary_key=True)
    code = Column(String, unique=True, nullable=False)
    name = Column(String, unique=True, nullable=False)
    account_type = Column(String, nullable=False)  # Asset, Liability, Equity, Revenue, Expense
    parent_name = Column(String, nullable=True)
    is_system = Column(Boolean, default=True)
    opening_balance = Column(Float, default=0.0)  # +ve = normal side (Dr for Asset/Exp, Cr for Liab/Eq/Rev)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.datetime.now)


class JournalEntry(Base):
    __tablename__ = 'journal_entries'
    id = Column(Integer, primary_key=True)
    entry_number = Column(String, unique=True, nullable=False, index=True)
    date = Column(Date, default=datetime.date.today, index=True)
    voucher_type = Column(String, default='Journal')  # Sales, Purchase, Receipt, Payment, Expense, Journal, Contra, CreditNote, DebitNote, StockAdj, Salary
    narration = Column(Text, nullable=True)
    ref_type = Column(String, nullable=True, index=True)
    ref_id = Column(Integer, nullable=True, index=True)
    total_amount = Column(Float, default=0.0)
    created_by = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    lines = relationship("JournalLine", back_populates="entry", cascade="all, delete-orphan")


class JournalLine(Base):
    __tablename__ = 'journal_lines'
    id = Column(Integer, primary_key=True)
    entry_id = Column(Integer, ForeignKey('journal_entries.id'), nullable=False)
    account_id = Column(Integer, ForeignKey('accounts.id'), nullable=False)
    debit = Column(Float, default=0.0)
    credit = Column(Float, default=0.0)
    line_note = Column(String, nullable=True)

    entry = relationship("JournalEntry", back_populates="lines")
    account = relationship("Account")

    @validates('debit', 'credit')
    def validate_line_amounts(self, key, value):
        if value is not None and value < 0:
            raise ValueError(f"Journal {key} cannot be negative ({value}).")
        return value


class AuditLog(Base):
    __tablename__ = 'audit_logs'
    id = Column(Integer, primary_key=True)
    timestamp = Column(DateTime, default=datetime.datetime.now, index=True)
    user_id = Column(Integer, nullable=True)
    username = Column(String, default='system')
    action = Column(String, nullable=False)       # CREATE, UPDATE, DELETE, LOCK, EXPORT, LOGIN
    entity_type = Column(String, nullable=False)  # SalesInvoice, PurchaseBill, StockAdjustment, etc.
    entity_id = Column(String, nullable=True)
    summary = Column(Text, nullable=True)


class ProductSerial(Base):
    __tablename__ = 'product_serials'
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    serial_no = Column(String, nullable=False, index=True)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    status = Column(String, default='InStock')  # InStock, Sold, Returned, Defective
    purchase_id = Column(Integer, ForeignKey('purchase_master.id'), nullable=True)
    sales_id = Column(Integer, ForeignKey('sales_master.id'), nullable=True)
    warranty_expiry = Column(Date, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    __table_args__ = (
        UniqueConstraint('product_id', 'serial_no', name='uq_product_serial_unit'),
    )

    product = relationship("Product")
    godown = relationship("Godown")


class StockAdjustment(Base):
    __tablename__ = 'stock_adjustments'
    id = Column(Integer, primary_key=True)
    adjustment_number = Column(String, unique=True, nullable=False)
    date = Column(Date, default=datetime.date.today)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    reason = Column(String, default='Physical Audit')  # Physical Audit, Damage, Shrinkage, Found Stock
    total_qty_delta = Column(Float, default=0.0)
    total_value_delta = Column(Float, default=0.0)
    notes = Column(Text, nullable=True)
    created_by = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    godown = relationship("Godown")
    items = relationship("StockAdjustmentItem", back_populates="adjustment", cascade="all, delete-orphan")


class StockAdjustmentItem(Base):
    __tablename__ = 'stock_adjustment_items'
    id = Column(Integer, primary_key=True)
    adjustment_id = Column(Integer, ForeignKey('stock_adjustments.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    system_qty = Column(Float, default=0.0)
    counted_qty = Column(Float, default=0.0)
    delta_qty = Column(Float, default=0.0)
    rate = Column(Float, default=0.0)
    value_delta = Column(Float, default=0.0)

    adjustment = relationship("StockAdjustment", back_populates="items")
    product = relationship("Product")


class QuotationMaster(Base):
    __tablename__ = 'quotation_master'
    id = Column(Integer, primary_key=True)
    doc_number = Column(String, unique=True, nullable=False, index=True)
    doc_type = Column(String, default='Quotation')  # Quotation, Proforma Invoice, Delivery Challan
    date = Column(Date, default=datetime.date.today)
    valid_until = Column(Date, nullable=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    status = Column(String, default='Open')  # Open, Converted, Cancelled
    gst_enabled = Column(Boolean, default=True)
    gst_type = Column(String, default='CGST+SGST')
    tax_mode = Column(String, default='inclusive')
    taxable_amount = Column(Float, default=0.0)
    total_cgst = Column(Float, default=0.0)
    total_sgst = Column(Float, default=0.0)
    total_igst = Column(Float, default=0.0)
    total_gst = Column(Float, default=0.0)
    round_off = Column(Float, default=0.0)
    total_amount = Column(Float, default=0.0)
    discount = Column(Float, default=0.0)
    notes = Column(Text, nullable=True)
    converted_sales_id = Column(Integer, ForeignKey('sales_master.id'), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    customer = relationship("Customer")
    godown = relationship("Godown")
    items = relationship("QuotationItem", back_populates="quotation", cascade="all, delete-orphan")


class QuotationItem(Base):
    __tablename__ = 'quotation_items'
    id = Column(Integer, primary_key=True)
    quotation_id = Column(Integer, ForeignKey('quotation_master.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    qty = Column(Float, default=1.0)
    base_qty = Column(Float, nullable=True)
    rate = Column(Float, default=0.0)
    unit = Column(String, nullable=True, default='Pcs')
    hsn_code = Column(String, nullable=True)
    serial_no = Column(String, nullable=True)
    gst_rate = Column(Float, default=0.0)
    taxable_value = Column(Float, default=0.0)
    tax_amount = Column(Float, default=0.0)
    cgst_amount = Column(Float, default=0.0)
    sgst_amount = Column(Float, default=0.0)
    igst_amount = Column(Float, default=0.0)

    quotation = relationship("QuotationMaster", back_populates="items")
    product = relationship("Product")


class SalesOrderMaster(Base):
    __tablename__ = 'sales_order_master'
    id = Column(Integer, primary_key=True)
    so_number = Column(String, unique=True, nullable=False, index=True)
    date = Column(Date, default=datetime.date.today)
    expected_date = Column(Date, nullable=True)
    customer_id = Column(Integer, ForeignKey('customers.id'), nullable=False)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    status = Column(String, default='Open')
    total_amount = Column(Float, default=0.0)
    notes = Column(Text, nullable=True)
    converted_sales_id = Column(Integer, ForeignKey('sales_master.id'), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    customer = relationship("Customer")
    godown = relationship("Godown")
    items = relationship("SalesOrderItem", back_populates="sales_order", cascade="all, delete-orphan")


class SalesOrderItem(Base):
    __tablename__ = 'sales_order_items'
    id = Column(Integer, primary_key=True)
    sales_order_id = Column(Integer, ForeignKey('sales_order_master.id'), nullable=False)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    qty = Column(Float, default=1.0)
    rate = Column(Float, default=0.0)
    unit = Column(String, nullable=True, default='Pcs')
    gst_rate = Column(Float, default=18.0)

    sales_order = relationship("SalesOrderMaster", back_populates="items")
    product = relationship("Product")


class ProductBatch(Base):
    __tablename__ = 'product_batches'
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)
    batch_no = Column(String, nullable=False, index=True)
    expiry_date = Column(Date, nullable=True)
    godown_id = Column(Integer, ForeignKey('godowns.id'), nullable=True)
    qty = Column(Float, default=0.0)
    unit_cost = Column(Float, default=0.0)
    purchase_id = Column(Integer, ForeignKey('purchase_master.id'), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.now)

    product = relationship("Product")
    godown = relationship("Godown")


class RecurringExpense(Base):
    __tablename__ = 'recurring_expenses'
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    category_id = Column(Integer, ForeignKey('expense_categories.id'), nullable=False)
    amount = Column(Float, default=0.0)
    frequency = Column(String, default='Monthly')
    next_due_date = Column(Date, default=datetime.date.today)
    last_run_date = Column(Date, nullable=True)
    payment_mode = Column(String, default='Cash')
    bank_id = Column(Integer, ForeignKey('bank_accounts.id'), nullable=True)
    payee = Column(String, nullable=True)
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True)

    category = relationship("ExpenseCategory")
    bank = relationship("BankAccount")
