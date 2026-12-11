import hashlib
import re
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, scoped_session
from models import Base, User, BankAccount, CashTransaction, BankTransaction, Setting, Category, FundTransfer, DirectTransaction, MoneyTransfer, SalesReturnMaster, SalesReturnItem, PurchaseReturnMaster, PurchaseReturnItem, Product, Brand, ProductModel, Unit, ExpenseCategory, Expense, Staff, StaffAttendance, StaffSalaryPayment, ExistingStockMaster, ExistingStockItem, PurchaseOrderMaster, PurchaseOrderItem, Godown, GodownStock, GodownTransfer, GodownTransferItem

DATABASE_URL = "sqlite:///inventory.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
session_factory = sessionmaker(bind=engine)
Session = scoped_session(session_factory)

def get_hash(password: str) -> str:
    return hashlib.sha256(password.encode('utf-8')).hexdigest()

def get_category_code(session, category_name: str) -> str:
    category = session.query(Category).filter(Category.name.ilike(category_name.strip())).first() if category_name else None
    if category:
        return str(category.id % 10)
    return "1"

def generate_next_product_code(session, category_name: str) -> str:
    category = session.query(Category).filter(Category.name.ilike(category_name.strip())).first() if category_name else None
    category_id = category.id if category else 1
    cat_code = str(category_id % 10) if category_id else "1"
    
    prefix = cat_code
    products = session.query(Product).filter(
        Product.product_code.like(f"{prefix}%")
    ).all()
    
    existing_nums = set()
    for p in products:
        if p.product_code and len(p.product_code) == 4 and p.product_code.startswith(prefix):
            try:
                num = int(p.product_code[1:])
                existing_nums.add(num)
            except ValueError:
                pass
                
    next_num = 1
    while next_num in existing_nums or session.query(Product).filter_by(product_code=f"{prefix}{next_num:03d}").first() is not None:
        next_num += 1
        
    return f"{prefix}{next_num:03d}"


def generate_next_expense_voucher(session) -> str:
    expenses = session.query(Expense.voucher_number).all()
    max_num = 0
    for (v_num,) in expenses:
        if v_num and v_num.startswith("EXP-"):
            try:
                num = int(v_num.split("-")[1])
                max_num = max(max_num, num)
            except Exception:
                pass
    return f"EXP-{(max_num + 1):06d}"

def generate_next_staff_code(session) -> str:
    staff_list = session.query(Staff.staff_code).all()
    max_num = 0
    for (s_code,) in staff_list:
        if s_code and s_code.startswith("EMP"):
            try:
                num = int(s_code.replace("EMP", ""))
                max_num = max(max_num, num)
            except Exception:
                pass
    return f"EMP{(max_num + 1):03d}"

def generate_next_salary_payment_number(session, payment_type="Salary") -> str:
    prefix = "ADV-" if payment_type == "Advance" else "SAL-"
    payments = session.query(StaffSalaryPayment.payment_number).filter(StaffSalaryPayment.payment_number.like(f"{prefix}%")).all()
    max_num = 0
    for (p_num,) in payments:
        if p_num and p_num.startswith(prefix):
            try:
                num = int(p_num.split("-")[1])
                max_num = max(max_num, num)
            except Exception:
                pass
    return f"{prefix}{(max_num + 1):05d}"

def generate_next_po_number(session) -> str:
    from models import PurchaseOrderMaster
    last_po = session.query(PurchaseOrderMaster.po_number).order_by(PurchaseOrderMaster.id.desc()).first()
    if last_po and last_po[0]:
        try:
            parts = last_po[0].split("-")
            num = int(parts[-1])
            return f"PO-{num + 1}"
        except Exception:
            pass
    count = session.query(PurchaseOrderMaster).count()
    return f"PO-{1001 + count}"


def generate_next_sales_return_number(session) -> str:
    from models import SalesReturnMaster
    returns = session.query(SalesReturnMaster.return_number).all()
    max_num = 1000
    for (r_no,) in returns:
        if r_no:
            match = re.search(r'(\d+)$', r_no.strip())
            if match:
                try:
                    num = int(match.group(1))
                    if num > max_num:
                        max_num = num
                except ValueError:
                    pass
    return f"SR-{max_num + 1}"


def generate_next_purchase_return_number(session) -> str:
    from models import PurchaseReturnMaster
    returns = session.query(PurchaseReturnMaster.return_number).all()
    max_num = 1000
    for (r_no,) in returns:
        if r_no:
            match = re.search(r'(\d+)$', r_no.strip())
            if match:
                try:
                    num = int(match.group(1))
                    if num > max_num:
                        max_num = num
                except ValueError:
                    pass
    return f"PR-{max_num + 1}"


def generate_next_godown_code(session) -> str:
    godowns = session.query(Godown.code).all()
    max_num = 0
    for (g_code,) in godowns:
        if g_code and g_code.startswith("GDN-"):
            try:
                num = int(g_code.split("-")[1])
                max_num = max(max_num, num)
            except Exception:
                pass
    return f"GDN-{(max_num + 1):03d}"


def generate_next_transfer_number(session) -> str:
    transfers = session.query(GodownTransfer.transfer_number).all()
    max_num = 1000
    for (t_num,) in transfers:
        if t_num and t_num.startswith("TRF-"):
            try:
                num = int(t_num.split("-")[1])
                max_num = max(max_num, num)
            except Exception:
                pass
    return f"TRF-{(max_num + 1)}"


def get_default_godown(session):
    """Returns default godown if configured, or None (meaning Main Shop is default)."""
    return session.query(Godown).filter_by(is_default=True, is_active=True).first()


def get_godown_stock(session, godown_id: int, product_id: int) -> float:
    if not godown_id or not product_id:
        return 0.0
    gs = session.query(GodownStock).filter_by(godown_id=godown_id, product_id=product_id).first()
    return gs.stock_qty if gs else 0.0


def get_shop_stock(session, product_id: int) -> float:
    """
    Returns available physical stock in Main Shop.
    Shop Stock = Total Product Stock - sum(Stock in all secondary godowns).
    """
    if not product_id:
        return 0.0
    from models import Product
    from sqlalchemy import func
    prod = session.query(Product).get(product_id)
    if not prod:
        return 0.0
    total_godown_stock = session.query(func.coalesce(func.sum(GodownStock.stock_qty), 0.0))\
        .filter(GodownStock.product_id == product_id).scalar() or 0.0
    return max(0.0, float(prod.stock_qty or 0.0) - float(total_godown_stock))


def get_location_stock(session, godown_id, product_id: int) -> float:
    """
    Returns available stock at a location.
    If godown_id is None: returns stock physically in the Main Shop.
    If godown_id is an integer: returns stock physically in that Godown.
    """
    if not godown_id:
        return get_shop_stock(session, product_id)
    return get_godown_stock(session, godown_id, product_id)


def adjust_godown_stock(session, godown_id: int, product_id: int, delta_qty: float):
    if not godown_id or not product_id:
        return None
    gs = session.query(GodownStock).filter_by(godown_id=godown_id, product_id=product_id).first()
    if not gs:
        gs = GodownStock(godown_id=godown_id, product_id=product_id, stock_qty=0.0)
        session.add(gs)
        session.flush()
    gs.stock_qty = max(0.0, (gs.stock_qty or 0.0) + delta_qty)
    session.flush()
    return gs


def init_db():
    Base.metadata.create_all(engine)
    
    # Schema migration: check and add missing columns to service_parts table
    from sqlalchemy import inspect, text
    inspector = inspect(engine)
    columns = [c['name'] for c in inspector.get_columns('service_parts')]
    if 'product_id' not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE service_parts ADD COLUMN product_id INTEGER REFERENCES products(id)"))
    if 'qty' not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE service_parts ADD COLUMN qty INTEGER DEFAULT 1"))

    # Schema migration: check and add description column to categories table
    cat_columns = [c['name'] for c in inspector.get_columns('categories')]
    if 'description' not in cat_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE categories ADD COLUMN description TEXT"))

    # Schema migration: check and add description column to brands table
    brand_columns = [c['name'] for c in inspector.get_columns('brands')]
    if 'description' not in brand_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE brands ADD COLUMN description TEXT"))

    # Schema migration: check and add category column to products table
    prod_columns = [c['name'] for c in inspector.get_columns('products')]
    if 'category' not in prod_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE products ADD COLUMN category TEXT NOT NULL DEFAULT 'Phones'"))
    if 'low_stock_limit' not in prod_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE products ADD COLUMN low_stock_limit INTEGER DEFAULT 5"))
    if 'product_code' not in prod_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE products ADD COLUMN product_code TEXT"))
    if 'unit' not in prod_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE products ADD COLUMN unit TEXT DEFAULT 'Pcs'"))
    if 'sub_unit' not in prod_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE products ADD COLUMN sub_unit TEXT"))
    if 'unit_conversion_qty' not in prod_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE products ADD COLUMN unit_conversion_qty REAL DEFAULT 1.0"))

    # Schema migration: check and add sub-unit columns to units table
    unit_cols = [c['name'] for c in inspector.get_columns('units')]
    if 'has_sub_unit' not in unit_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE units ADD COLUMN has_sub_unit INTEGER DEFAULT 0"))
    if 'sub_unit_id' not in unit_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE units ADD COLUMN sub_unit_id INTEGER REFERENCES units(id)"))
    if 'sub_unit_name' not in unit_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE units ADD COLUMN sub_unit_name TEXT"))
    if 'conversion_rate' not in unit_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE units ADD COLUMN conversion_rate REAL DEFAULT 1.0"))

    # Schema migration: check and add base_qty to line item tables
    for tbl in ('purchase_items', 'sales_items', 'sales_return_items', 'purchase_return_items', 'existing_stock_items', 'purchase_order_items'):
        cols = [c['name'] for c in inspector.get_columns(tbl)]
        if 'base_qty' not in cols:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN base_qty REAL"))

    # Schema migration: check and add unit column to items tables
    pur_item_cols = [c['name'] for c in inspector.get_columns('purchase_items')]
    if 'unit' not in pur_item_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE purchase_items ADD COLUMN unit TEXT DEFAULT 'Pcs'"))

    sales_item_cols = [c['name'] for c in inspector.get_columns('sales_items')]
    if 'unit' not in sales_item_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE sales_items ADD COLUMN unit TEXT DEFAULT 'Pcs'"))

    pur_ret_item_cols = [c['name'] for c in inspector.get_columns('purchase_return_items')]
    if 'unit' not in pur_ret_item_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE purchase_return_items ADD COLUMN unit TEXT DEFAULT 'Pcs'"))

    sales_ret_item_cols = [c['name'] for c in inspector.get_columns('sales_return_items')]
    if 'unit' not in sales_ret_item_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE sales_return_items ADD COLUMN unit TEXT DEFAULT 'Pcs'"))

    # Schema migration: check and add missing columns to suppliers table
    supp_columns = [c['name'] for c in inspector.get_columns('suppliers')]
    if 'bank_name' not in supp_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE suppliers ADD COLUMN bank_name TEXT"))
    if 'account_number' not in supp_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE suppliers ADD COLUMN account_number TEXT"))
    if 'ifsc_code' not in supp_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE suppliers ADD COLUMN ifsc_code TEXT"))
    if 'upi_id' not in supp_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE suppliers ADD COLUMN upi_id TEXT"))

    # Schema migration: check and add missing columns to bank_accounts table
    bank_columns = [c['name'] for c in inspector.get_columns('bank_accounts')]
    if 'account_number' not in bank_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE bank_accounts ADD COLUMN account_number TEXT"))
    if 'account_type' not in bank_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE bank_accounts ADD COLUMN account_type TEXT DEFAULT 'Current'"))

    # Schema migration: check and add purchase_id to payments table
    pay_columns = [c['name'] for c in inspector.get_columns('payments')]
    if 'purchase_id' not in pay_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE payments ADD COLUMN purchase_id INTEGER REFERENCES purchase_master(id)"))
    if 'sales_id' not in pay_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE payments ADD COLUMN sales_id INTEGER REFERENCES sales_master(id)"))
    if 'job_id' not in pay_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE payments ADD COLUMN job_id INTEGER REFERENCES service_jobs(id)"))
        # Backfill existing service payments for jobs with paid_amount > 0
        try:
            import datetime
            from models import ServiceJob, Payment, Customer
            s = Session()
            jobs_with_pay = s.query(ServiceJob).filter(ServiceJob.paid_amount > 0).all()
            for j in jobs_with_pay:
                existing_p = s.query(Payment).filter_by(job_id=j.id).first()
                if not existing_p:
                    cust = s.query(Customer).filter_by(mobile=j.mobile).first()
                    cust_id = cust.id if cust else 1
                    j_date = j.created_at.date() if isinstance(j.created_at, datetime.datetime) else datetime.date.today()
                    p = Payment(
                        date=j_date,
                        party_type='customer',
                        party_id=cust_id,
                        amount=j.paid_amount,
                        payment_mode='Cash',
                        job_id=j.id,
                        remarks=f"Payment for repair job card {j.job_number}"
                    )
                    s.add(p)
            s.commit()
            s.close()
        except Exception as err:
            print(f"Service payment backfill notice: {err}")

    # Schema migration: check and add columns to users table
    user_columns = [c['name'] for c in inspector.get_columns('users')]
    if 'full_name' not in user_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN full_name TEXT"))
    if 'is_active' not in user_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN is_active INTEGER DEFAULT 1"))
    if 'last_login' not in user_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN last_login DATETIME"))
    if 'created_at' not in user_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN created_at DATETIME"))
    if 'permissions' not in user_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN permissions TEXT"))

    # Schema migration: check and add advance_payment, onsite installation, and contractor payout columns to service_jobs
    serv_cols = [c['name'] for c in inspector.get_columns('service_jobs')]
    with engine.begin() as conn:
        if 'estimate_amount' not in serv_cols:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN estimate_amount REAL DEFAULT 0.0"))
        if 'advance_payment' not in serv_cols:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN advance_payment REAL DEFAULT 0.0"))
        if 'job_type' not in serv_cols:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN job_type TEXT DEFAULT 'In-Shop Repair'"))
        if 'customer_address' not in serv_cols:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN customer_address TEXT"))
        if 'technician_type' not in serv_cols:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN technician_type TEXT DEFAULT 'Monthly Staff'"))
        if 'contractor_cost' not in serv_cols:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN contractor_cost REAL DEFAULT 0.0"))
        if 'contractor_paid' not in serv_cols:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN contractor_paid INTEGER DEFAULT 0"))
        if 'contractor_payment_mode' not in serv_cols:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN contractor_payment_mode TEXT DEFAULT 'Cash'"))
        if 'contractor_bank_id' not in serv_cols:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN contractor_bank_id INTEGER REFERENCES bank_accounts(id)"))
        if 'contractor_expense_id' not in serv_cols:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN contractor_expense_id INTEGER REFERENCES expenses(id)"))

    # Schema migration: check and add missing GST columns to suppliers
    if 'gst' not in supp_columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE suppliers ADD COLUMN gst TEXT"))

    # Schema migration: check and add GST columns to purchase_master
    pur_master_cols = [c['name'] for c in inspector.get_columns('purchase_master')]
    if 'gst_enabled' not in pur_master_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE purchase_master ADD COLUMN gst_enabled INTEGER DEFAULT 0"))
            conn.execute(text("ALTER TABLE purchase_master ADD COLUMN gst_type TEXT DEFAULT 'CGST+SGST'"))
            conn.execute(text("ALTER TABLE purchase_master ADD COLUMN taxable_amount REAL DEFAULT 0.0"))
            conn.execute(text("ALTER TABLE purchase_master ADD COLUMN total_cgst REAL DEFAULT 0.0"))
            conn.execute(text("ALTER TABLE purchase_master ADD COLUMN total_sgst REAL DEFAULT 0.0"))
            conn.execute(text("ALTER TABLE purchase_master ADD COLUMN total_igst REAL DEFAULT 0.0"))
            conn.execute(text("ALTER TABLE purchase_master ADD COLUMN total_gst REAL DEFAULT 0.0"))

    # Schema migration: check and add missing columns to products table
    prod_cols = [c['name'] for c in inspector.get_columns('products')]
    if 'hsn_code' not in prod_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE products ADD COLUMN hsn_code TEXT"))

    # Schema migration: check and add GST columns to sales_master
    sales_master_cols = [c['name'] for c in inspector.get_columns('sales_master')]
    if 'gst_enabled' not in sales_master_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE sales_master ADD COLUMN gst_enabled INTEGER DEFAULT 0"))
            conn.execute(text("ALTER TABLE sales_master ADD COLUMN gst_type TEXT DEFAULT 'CGST+SGST'"))
            conn.execute(text("ALTER TABLE sales_master ADD COLUMN taxable_amount REAL DEFAULT 0.0"))
            conn.execute(text("ALTER TABLE sales_master ADD COLUMN total_cgst REAL DEFAULT 0.0"))
            conn.execute(text("ALTER TABLE sales_master ADD COLUMN total_sgst REAL DEFAULT 0.0"))
            conn.execute(text("ALTER TABLE sales_master ADD COLUMN total_igst REAL DEFAULT 0.0"))
            conn.execute(text("ALTER TABLE sales_master ADD COLUMN total_gst REAL DEFAULT 0.0"))

    # Schema migration: check and add Tally/GST invoice metadata columns to sales_master
    sales_extra_cols = [
        ("round_off", "REAL DEFAULT 0.0"),
        ("tax_mode", "TEXT DEFAULT 'inclusive'"),
        ("delivery_note", "TEXT"),
        ("payment_terms", "TEXT"),
        ("reference_no", "TEXT"),
        ("other_references", "TEXT"),
        ("buyer_order_no", "TEXT"),
        ("buyer_order_date", "TEXT"),
        ("dispatch_doc_no", "TEXT"),
        ("delivery_note_date", "TEXT"),
        ("dispatched_through", "TEXT"),
        ("destination", "TEXT"),
        ("terms_of_delivery", "TEXT"),
        ("place_of_supply", "TEXT"),
    ]
    with engine.begin() as conn:
        for col_name, col_def in sales_extra_cols:
            if col_name not in sales_master_cols:
                conn.execute(text(f"ALTER TABLE sales_master ADD COLUMN {col_name} {col_def}"))

    # Schema migration: check and add GST & invoice detail columns to line items
    for tbl in ('purchase_items', 'sales_items', 'purchase_return_items', 'sales_return_items'):
        cols = [c['name'] for c in inspector.get_columns(tbl)]
        if 'gst_rate' not in cols:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN gst_rate REAL DEFAULT 0.0"))
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN cgst_amount REAL DEFAULT 0.0"))
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN sgst_amount REAL DEFAULT 0.0"))
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN igst_amount REAL DEFAULT 0.0"))
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN tax_amount REAL DEFAULT 0.0"))
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN taxable_value REAL DEFAULT 0.0"))
        if tbl == 'sales_items':
            with engine.begin() as conn:
                if 'hsn_code' not in cols:
                    conn.execute(text("ALTER TABLE sales_items ADD COLUMN hsn_code TEXT"))
                if 'serial_no' not in cols:
                    conn.execute(text("ALTER TABLE sales_items ADD COLUMN serial_no TEXT"))

    # Schema migration: check and add godown_id to master tables
    for tbl in ('purchase_master', 'sales_master', 'existing_stock_master', 'purchase_return_master', 'sales_return_master'):
        cols = [c['name'] for c in inspector.get_columns(tbl)]
        if 'godown_id' not in cols:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN godown_id INTEGER REFERENCES godowns(id)"))

    session = Session()
    try:
        # Update existing users with role 'Admin' to 'Administrator'
        with engine.begin() as conn:
            conn.execute(text("UPDATE users SET role = 'Administrator' WHERE role = 'Admin'"))

        # 1. Seed admin user if it doesn't exist
        admin = session.query(User).filter_by(username='admin').first()
        if not admin:
            admin_user = User(
                username='admin',
                password_hash=get_hash('admin'),
                full_name='System Administrator',
                role='Administrator',
                is_active=True
            )
            session.add(admin_user)
        else:
            if not admin.full_name:
                admin.full_name = 'System Administrator'
            if admin.role != 'Administrator':
                admin.role = 'Administrator'
            admin.is_active = True
            
        # 2. Seed bank accounts and opening transactions if empty
        bank_count = session.query(BankAccount).count()
        if bank_count == 0:
            icici = BankAccount(bank_name="ICICI Bank", account_name="ICICI Current A/c", balance=0.0)
            sbi = BankAccount(bank_name="SBI Bank", account_name="SBI Savings A/c", balance=0.0)
            session.add(icici)
            session.add(sbi)
            session.commit() # commit to generate ids
            
            # Record bank opening transactions
            tx_icici = BankTransaction(
                transaction_type='deposit',
                account_id=icici.id,
                amount=0.0,
                source_type='direct',
                description="Opening Balance"
            )
            tx_sbi = BankTransaction(
                transaction_type='deposit',
                account_id=sbi.id,
                amount=0.0,
                source_type='direct',
                description="Opening Balance"
            )
            session.add(tx_icici)
            session.add(tx_sbi)
            
        # 3. Seed Cash opening balance if cash transactions are empty
        cash_tx_count = session.query(CashTransaction).count()
        if cash_tx_count == 0:
            opening_cash = CashTransaction(
                transaction_type='in',
                amount=0.0,
                source_type='direct',
                description="Opening Balance"
            )
            session.add(opening_cash)

        # 4. Seed default settings
        shop_name = session.query(Setting).filter_by(key='shop_name').first()
        if not shop_name:
            session.add(Setting(key='shop_name', value='SUN COMPUTERS,'))
        shop_contact = session.query(Setting).filter_by(key='shop_contact').first()
        if not shop_contact:
            session.add(Setting(key='shop_contact', value='8122913041, 8667729988'))
        shop_address = session.query(Setting).filter_by(key='shop_address').first()
        if not shop_address:
            session.add(Setting(key='shop_address', value='PARIBALAN COMPLEX. MANAMELKUDI. 614620'))
        shop_gst = session.query(Setting).filter_by(key='shop_gst').first()
        if not shop_gst:
            session.add(Setting(key='shop_gst', value='27AAAAA1111A1Z1'))
        low_stock_limit = session.query(Setting).filter_by(key='low_stock_limit').first()
        if not low_stock_limit:
            session.add(Setting(key='low_stock_limit', value='5'))
        enable_repair = session.query(Setting).filter_by(key='enable_repair_service').first()
        if not enable_repair:
            session.add(Setting(key='enable_repair_service', value='true'))
        enable_money = session.query(Setting).filter_by(key='enable_money_transfer').first()
        if not enable_money:
            session.add(Setting(key='enable_money_transfer', value='true'))
        enable_imei = session.query(Setting).filter_by(key='enable_imei_tracking').first()
        if not enable_imei:
            session.add(Setting(key='enable_imei_tracking', value='true'))

        enable_gst = session.query(Setting).filter_by(key='enable_gst').first()
        if not enable_gst:
            session.add(Setting(key='enable_gst', value='false'))

        theme_color = session.query(Setting).filter_by(key='theme_color').first()
        if not theme_color:
            session.add(Setting(key='theme_color', value='#8fd53b'))

        invoice_defaults = {
            'shop_email': '',
            'shop_state': '',
            'shop_state_code': '',
            'shop_bank_holder': '',
            'shop_bank_name': '',
            'shop_bank_account': '',
            'shop_bank_ifsc': '',
            'shop_jurisdiction': '',
            'shop_tagline': '',
            'invoice_warranty_note': 'WARRANTY HAS TO BE CLAIMED FROM MANUFACTURER ONLY',
            'shop_declaration': 'We declare that this invoice shows the actual price of the goods described and that all particulars are true and correct. All items warranty by direct company service center.',
        }
        for k, v in invoice_defaults.items():
            if not session.query(Setting).filter_by(key=k).first():
                session.add(Setting(key=k, value=v))

        # 5. Seed default categories if empty or missing requested standard categories
        default_categories = [
            ("Accessories", "Mobile and computer accessories"),
            ("Spares", "Spare parts and replacement components"),
            ("Sellables", "Retail items, handsets and merchandise"),
            ("General", "General inventory items")
        ]
        existing_cats = {c.name.lower(): c for c in session.query(Category).all()}
        for cat_name, cat_desc in default_categories:
            if cat_name.lower() not in existing_cats:
                session.add(Category(name=cat_name, description=cat_desc))
            elif not existing_cats[cat_name.lower()].description and cat_desc:
                existing_cats[cat_name.lower()].description = cat_desc
        session.commit()

        # 6. Seed default/existing brands if empty
        brand_count = session.query(Brand).count()
        if brand_count == 0:
            existing_brands = {b[0].strip() for b in session.query(Product.brand).distinct() if b[0] and b[0].strip()}
            default_brands = ["Apple", "Samsung", "Xiaomi", "Vivo", "Oppo", "Realme", "OnePlus"]
            all_brands = sorted(list(existing_brands.union(default_brands)))
            for b_name in all_brands:
                session.add(Brand(name=b_name))
            session.commit()

        # 7. Seed default/existing models if empty
        model_count = session.query(ProductModel).count()
        if model_count == 0:
            brand_map = {b.name.lower(): b for b in session.query(Brand).all()}
            existing_models = session.query(Product.model, Product.brand).distinct().all()
            added_model_names = set()
            for m_tuple in existing_models:
                m_name = m_tuple[0].strip() if m_tuple[0] else ""
                b_name = m_tuple[1].strip() if m_tuple[1] else ""
                if m_name and m_name.lower() not in added_model_names:
                    brand_obj = brand_map.get(b_name.lower())
                    session.add(ProductModel(
                        name=m_name,
                        brand_id=brand_obj.id if brand_obj else None,
                        brand_name=brand_obj.name if brand_obj else (b_name or None)
                    ))
                    added_model_names.add(m_name.lower())
            session.commit()

        # 8. Backfill existing products without product_code
        prods_to_backfill = session.query(Product).filter((Product.product_code == None) | (Product.product_code == "")).all()
        for p in prods_to_backfill:
            p.product_code = generate_next_product_code(session, p.category)
            session.commit()

        # 9. Seed default units if empty
        unit_count = session.query(Unit).count()
        if unit_count == 0:
            default_units = [
                ("Pcs", "Pieces"),
                ("Box", "Box"),
                ("Kg", "Kilograms"),
                ("Grams", "Grams"),
                ("Ltr", "Litres"),
                ("Meter", "Meters"),
                ("Mtr", "Meters"),
                ("Nos", "Numbers"),
                ("Pack", "Pack"),
                ("Set", "Set"),
                ("Coil", "Coil")
            ]
            for u_name, u_desc in default_units:
                session.add(Unit(name=u_name, description=u_desc))
            session.commit()

        # Ensure Meter exists
        meter_unit = session.query(Unit).filter(Unit.name.ilike('meter')).first()
        if not meter_unit:
            meter_unit = Unit(name="Meter", description="Meters")
            session.add(meter_unit)
            session.commit()

        # Ensure Coil exists and has default sub-unit Meter (1 Coil = 100 Meter) if not configured
        coil_unit = session.query(Unit).filter(Unit.name.ilike('coil')).first()
        if not coil_unit:
            coil_unit = Unit(
                name="Coil",
                description="Coil (Wire / Cable)",
                has_sub_unit=True,
                sub_unit_id=meter_unit.id,
                sub_unit_name=meter_unit.name,
                conversion_rate=100.0
            )
            session.add(coil_unit)
            session.commit()


        # 10. Seed default expense categories if empty
        exp_cat_count = session.query(ExpenseCategory).count()
        if exp_cat_count == 0:
            default_exp_cats = [
                ("Shop Rent", "Monthly shop premises rent"),
                ("Electricity Bill", "Monthly EB / power utility bills"),
                ("Contract Labour & Technician Charges", "Payouts and labor charges for contract engineers and external mechanics"),
                ("Tea & Refreshments", "Staff and customer tea, snacks, and water"),
                ("Internet & Telephone", "Shop broadband internet and mobile recharge"),
                ("Staff Welfare", "Staff lunch, health, and welfare expenses"),
                ("Transportation & Fuel", "Delivery, courier, and travel fuel expenses"),
                ("Stationery & Printing", "Paper, bill rolls, pens, and printing"),
                ("Shop Maintenance", "Cleaning, repairs, lighting, and electrical work"),
                ("Marketing & Promotion", "Pamphlets, local ads, and signage"),
                ("Miscellaneous Expense", "Other small daily shop expenses")
            ]
            for c_name, c_desc in default_exp_cats:
                session.add(ExpenseCategory(name=c_name, description=c_desc))
            session.commit()
        else:
            # Ensure Contract Labour & Technician Charges category exists
            contract_cat = session.query(ExpenseCategory).filter(ExpenseCategory.name.ilike('%Contract Labour%')).first()
            if not contract_cat:
                session.add(ExpenseCategory(
                    name="Contract Labour & Technician Charges",
                    description="Payouts and labor charges for contract engineers and external mechanics"
                ))
                session.commit()

        # 11. Godowns are optional secondary storage locations.
        # Main Shop is the default receiving and dispatch location (godown_id=None).
        # Existing and new stock defaults to Main Shop unless an optional godown is selected.
        session.commit()
    except Exception as e:
        session.rollback()
        print(f"Error seeding DB: {e}")
    finally:
        session.close()

if __name__ == "__main__":
    init_db()
    print("Database initialized successfully.")
