import datetime
import hashlib
import json
import os
import re
import sqlite3
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, scoped_session
from models import (
    Base, User, BankAccount, CashTransaction, BankTransaction, Setting, Category,
    FundTransfer, DirectTransaction, MoneyTransfer, SalesReturnMaster, SalesReturnItem,
    PurchaseReturnMaster, PurchaseReturnItem, Product, Brand, ProductModel, Unit,
    ExpenseCategory, Expense, Staff, StaffAttendance, StaffSalaryPayment,
    ExistingStockMaster, ExistingStockItem, PurchaseOrderMaster, PurchaseOrderItem,
    Godown, GodownStock, GodownTransfer, GodownTransferItem,
    Account, JournalEntry, JournalLine, AuditLog, ProductSerial,
    StockAdjustment, StockAdjustmentItem, QuotationMaster, QuotationItem
)

COMPANIES_FILE = "companies.json"
COMPANIES_DIR = "companies"
DEFAULT_DB_PATH = "inventory.db"


def _sqlite_url(db_path: str) -> str:
    norm = os.path.normpath(db_path).replace("\\", "/")
    return f"sqlite:///{norm}"


def _read_shop_name_from_sqlite(db_path: str) -> str:
    if not os.path.exists(db_path):
        return "Default Company"
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='settings'")
        if cur.fetchone():
            cur.execute("SELECT value FROM settings WHERE key='shop_name'")
            row = cur.fetchone()
            if row and row[0]:
                conn.close()
                return str(row[0]).strip()
        conn.close()
    except Exception:
        pass
    return "Default Company"


def load_companies_registry() -> dict:
    """Return company registry dict, preserving existing inventory.db as default company."""
    if os.path.exists(COMPANIES_FILE):
        try:
            with open(COMPANIES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and data.get("companies"):
                if not data.get("active_company_id"):
                    data["active_company_id"] = data["companies"][0]["id"]
                return data
        except Exception:
            pass
    default_name = _read_shop_name_from_sqlite(DEFAULT_DB_PATH)
    return {
        "active_company_id": "default",
        "companies": [
            {
                "id": "default",
                "name": default_name,
                "db_path": DEFAULT_DB_PATH,
                "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        ],
    }


def save_companies_registry(data: dict):
    with open(COMPANIES_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def ensure_companies_registry() -> dict:
    reg = load_companies_registry()
    if not os.path.exists(COMPANIES_FILE):
        save_companies_registry(reg)
    return reg


def is_login_company_controls_enabled() -> bool:
    reg = load_companies_registry()
    return bool(reg.get("show_login_company_controls", True))


def set_login_company_controls_enabled(enabled: bool):
    reg = ensure_companies_registry()
    reg["show_login_company_controls"] = bool(enabled)
    save_companies_registry(reg)


def get_active_company() -> dict:
    reg = load_companies_registry()
    active_id = reg.get("active_company_id")
    for c in reg.get("companies", []):
        if c.get("id") == active_id:
            return c
    return reg["companies"][0]


def get_active_db_path() -> str:
    comp = get_active_company()
    db_path = comp.get("db_path") or DEFAULT_DB_PATH
    if db_path != DEFAULT_DB_PATH and not os.path.exists(db_path):
        # Fallback if a custom company DB was manually removed
        parent = os.path.dirname(db_path)
        if not parent or not os.path.exists(parent):
            return DEFAULT_DB_PATH
    return db_path


def get_company_invoices_dir() -> str:
    """Return company-scoped invoice output folder (keeps 'invoices' for default company)."""
    comp_id = get_active_company().get("id", "default")
    path = "invoices" if comp_id == "default" else os.path.join("invoices", comp_id)
    os.makedirs(path, exist_ok=True)
    return path


def get_company_backups_dir() -> str:
    """Return company-scoped backup output folder (keeps 'backups' for default company)."""
    comp_id = get_active_company().get("id", "default")
    path = "backups" if comp_id == "default" else os.path.join("backups", comp_id)
    os.makedirs(path, exist_ok=True)
    return path


def get_company_statements_dir() -> str:
    """Return company-scoped statements/reports output folder."""
    comp_id = get_active_company().get("id", "default")
    path = "statements" if comp_id == "default" else os.path.join("statements", comp_id)
    os.makedirs(path, exist_ok=True)
    return path


_CURRENT_USER_CTX = {"username": "system", "user_id": None}


def set_current_user(username: str, user_id=None):
    _CURRENT_USER_CTX["username"] = (username or "system").strip() or "system"
    _CURRENT_USER_CTX["user_id"] = user_id


def get_current_user() -> dict:
    return dict(_CURRENT_USER_CTX)


DATABASE_URL = _sqlite_url(get_active_db_path())

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
session_factory = sessionmaker(bind=engine)
Session = scoped_session(session_factory)


def _bind_engine(db_path: str):
    global engine, session_factory, Session, DATABASE_URL
    try:
        Session.remove()
    except Exception:
        pass
    try:
        engine.dispose()
    except Exception:
        pass
    parent = os.path.dirname(db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    DATABASE_URL = _sqlite_url(db_path)
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
    session_factory.configure(bind=engine)
    Session.configure(bind=engine)
    return engine


def switch_company_db(company_id: str) -> dict:
    """Switch active database connection to the given company ID and initialize schema."""
    reg = ensure_companies_registry()
    target = next((c for c in reg.get("companies", []) if c.get("id") == company_id), None)
    if not target:
        raise ValueError(f"Company '{company_id}' not found.")
    _bind_engine(target["db_path"])
    reg["active_company_id"] = company_id
    save_companies_registry(reg)
    init_db()
    return target


def create_company(name: str, contact: str = "", address: str = "", gst: str = "",
                   enable_gst: bool = True, admin_username: str = "admin", admin_password: str = "admin",
                   activate: bool = True) -> dict:
    """Create a brand new isolated company database, initialize defaults, and optionally switch to it."""
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Company name is required.")

    reg = ensure_companies_registry()
    prev_active_id = reg.get("active_company_id")
    slug = re.sub(r'[^a-z0-9]+', '_', clean_name.lower()).strip('_') or "company"
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    comp_id = f"comp_{stamp}"
    existing_ids = {c.get("id") for c in reg.get("companies", [])}
    counter = 1
    while comp_id in existing_ids:
        counter += 1
        comp_id = f"comp_{stamp}_{counter}"

    os.makedirs(COMPANIES_DIR, exist_ok=True)
    db_path = f"{COMPANIES_DIR}/{slug}_{stamp}{'' if counter == 1 else f'_{counter}'}.db"

    entry = {
        "id": comp_id,
        "name": clean_name,
        "db_path": db_path,
        "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    reg["companies"].append(entry)
    reg["active_company_id"] = comp_id if activate else prev_active_id
    save_companies_registry(reg)

    _bind_engine(db_path)
    init_db()

    # Apply company profile & admin credentials to the newly initialized database
    from utils.formatters import get_state_from_gstin
    state_name, state_code = get_state_from_gstin(gst)
    session = Session()
    try:
        def _set(k, v):
            row = session.query(Setting).filter_by(key=k).first()
            if not row:
                session.add(Setting(key=k, value=v))
            else:
                row.value = v

        _set("shop_name", clean_name)
        _set("shop_contact", (contact or "").strip())
        _set("shop_address", (address or "").strip())
        _set("shop_gst", (gst or "").strip().upper())
        _set("shop_state", state_name)
        _set("shop_state_code", state_code)
        _set("shop_logo", "")
        _set("enable_gst", "true" if enable_gst else "false")

        uname = (admin_username or "admin").strip() or "admin"
        pwd = admin_password or "admin"
        admin_user = session.query(User).filter_by(username="admin").first()
        if admin_user:
            admin_user.username = uname
            admin_user.password_hash = get_hash(pwd)
            admin_user.full_name = f"{clean_name} Administrator"
            admin_user.role = "Administrator"
            admin_user.is_active = True
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    if not activate and prev_active_id:
        prev_target = next((c for c in reg.get("companies", []) if c.get("id") == prev_active_id), None)
        if prev_target:
            _bind_engine(prev_target["db_path"])

    return entry


def rename_company(company_id: str, new_name: str):
    clean = (new_name or "").strip()
    if not clean:
        raise ValueError("Company name cannot be empty.")
    reg = ensure_companies_registry()
    for c in reg.get("companies", []):
        if c.get("id") == company_id:
            c["name"] = clean
            break
    save_companies_registry(reg)
    if reg.get("active_company_id") == company_id:
        sync_active_company_name(clean)


def sync_active_company_name(new_name: str):
    clean = (new_name or "").strip()
    if not clean:
        return
    reg = ensure_companies_registry()
    active_id = reg.get("active_company_id")
    changed = False
    for c in reg.get("companies", []):
        if c.get("id") == active_id and c.get("name") != clean:
            c["name"] = clean
            changed = True
            break
    if changed:
        save_companies_registry(reg)


def delete_company(company_id: str):
    reg = ensure_companies_registry()
    if reg.get("active_company_id") == company_id:
        raise ValueError("Cannot delete the currently active company. Switch to another company first.")
    if len(reg.get("companies", [])) <= 1:
        raise ValueError("Cannot delete the last remaining company.")
    target = next((c for c in reg["companies"] if c.get("id") == company_id), None)
    if not target:
        raise ValueError("Company not found.")
    reg["companies"] = [c for c in reg["companies"] if c.get("id") != company_id]
    save_companies_registry(reg)
    db_path = target.get("db_path")
    if db_path and os.path.abspath(db_path) != os.path.abspath(DEFAULT_DB_PATH) and os.path.exists(db_path):
        try:
            os.remove(db_path)
        except Exception:
            pass

def get_hash(password: str) -> str:
    """Hash password with salted PBKDF2-HMAC-SHA256."""
    import secrets
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac('sha256', (password or '').encode('utf-8'), salt, 100000)
    return f"pbkdf2$100000${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify password against salted PBKDF2-HMAC-SHA256 or legacy unsalted SHA-256."""
    import hmac
    if not stored_hash:
        return False
    if stored_hash.startswith("pbkdf2$"):
        try:
            _, iter_str, salt_hex, dk_hex = stored_hash.split("$", 3)
            dk = hashlib.pbkdf2_hmac(
                'sha256', (password or '').encode('utf-8'), bytes.fromhex(salt_hex), int(iter_str)
            )
            return hmac.compare_digest(dk.hex(), dk_hex)
        except Exception:
            return False
    legacy = hashlib.sha256((password or '').encode('utf-8')).hexdigest()
    return hmac.compare_digest(legacy, stored_hash)


def upgrade_password_hash_if_legacy(session, user, plain_password: str):
    """Upgrade legacy unsalted SHA-256 password hashes on successful login."""
    if user and user.password_hash and not user.password_hash.startswith("pbkdf2$"):
        user.password_hash = get_hash(plain_password)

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


def _next_prefixed_number(rows, prefix: str, start: int = 1001) -> str:
    max_num = start - 1
    for (val,) in rows:
        if val:
            m = re.search(r'(\d+)$', str(val).strip())
            if m:
                try:
                    max_num = max(max_num, int(m.group(1)))
                except ValueError:
                    pass
    return f"{prefix}{max_num + 1}"


def generate_next_journal_number(session) -> str:
    return _next_prefixed_number(session.query(JournalEntry.entry_number).all(), "JV-")


def generate_next_adjustment_number(session) -> str:
    return _next_prefixed_number(session.query(StockAdjustment.adjustment_number).all(), "ADJ-")


def generate_next_quotation_number(session, doc_type: str = "Quotation") -> str:
    prefix_map = {
        "Quotation": "QT-",
        "Proforma Invoice": "PI-",
        "Delivery Challan": "DC-",
    }
    prefix = prefix_map.get(doc_type, "QT-")
    rows = session.query(QuotationMaster.doc_number).filter(QuotationMaster.doc_number.like(f"{prefix}%")).all()
    return _next_prefixed_number(rows, prefix)


def generate_next_sales_order_number(session) -> str:
    from models import SalesOrderMaster
    return _next_prefixed_number(session.query(SalesOrderMaster.so_number).all(), "SO-")


def generate_next_sales_invoice_number(session) -> str:
    from models import SalesMaster
    return _next_prefixed_number(session.query(SalesMaster.invoice_number).all(), "INV-")


def generate_next_purchase_invoice_number(session) -> str:
    from models import PurchaseMaster
    return _next_prefixed_number(session.query(PurchaseMaster.invoice_number).all(), "PUR-")


def get_accounting_lock_date(session=None):
    """Return locked-through date (datetime.date) if configured, else None."""
    own = session is None
    sess = Session() if own else session
    try:
        row = sess.query(Setting).filter_by(key='accounting_lock_date').first()
        if row and row.value and row.value.strip():
            return datetime.date.fromisoformat(row.value.strip()[:10])
    except Exception:
        pass
    finally:
        if own:
            sess.close()
    return None


def validate_period_open(tx_date, session=None):
    """Return (is_open: bool, message: str) indicating whether tx_date is after the accounting lock date."""
    if tx_date is None:
        return True, ""
    if isinstance(tx_date, datetime.datetime):
        tx_date = tx_date.date()
    lock_dt = get_accounting_lock_date(session)
    if lock_dt and tx_date <= lock_dt:
        return False, (
            f"Accounting period is locked through {lock_dt.strftime('%Y-%m-%d')}. "
            f"Transactions on or before that date cannot be created, edited, or deleted."
        )
    return True, ""


def record_audit_log(session, action: str, entity_type: str, entity_id=None, summary: str = "", username: str = None, user_id=None):
    """Record an immutable audit entry inside the active session (non-fatal)."""
    try:
        ctx = get_current_user()
        uname = username if (username and username != "system") else ctx.get("username", "system")
        uid = user_id if user_id is not None else ctx.get("user_id")
        session.add(AuditLog(
            user_id=uid,
            username=uname or "system",
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            summary=summary,
        ))
    except Exception as e:
        print(f"Audit log notice: {e}")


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

    # Enterprise migrations: Customer credit controls, Purchase tax_mode/round_off, Service GST, Return GST headers
    cust_cols = [c['name'] for c in inspector.get_columns('customers')]
    with engine.begin() as conn:
        if 'credit_limit' not in cust_cols:
            conn.execute(text("ALTER TABLE customers ADD COLUMN credit_limit REAL DEFAULT 0.0"))
        if 'credit_days' not in cust_cols:
            conn.execute(text("ALTER TABLE customers ADD COLUMN credit_days INTEGER DEFAULT 0"))

    pur_cols_m = [c['name'] for c in inspector.get_columns('purchase_master')]
    with engine.begin() as conn:
        if 'tax_mode' not in pur_cols_m:
            conn.execute(text("ALTER TABLE purchase_master ADD COLUMN tax_mode TEXT DEFAULT 'exclusive'"))
        if 'round_off' not in pur_cols_m:
            conn.execute(text("ALTER TABLE purchase_master ADD COLUMN round_off REAL DEFAULT 0.0"))

    srv_cols_m = [c['name'] for c in inspector.get_columns('service_jobs')]
    with engine.begin() as conn:
        if 'gst_enabled' not in srv_cols_m:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN gst_enabled INTEGER DEFAULT 0"))
        if 'gst_rate' not in srv_cols_m:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN gst_rate REAL DEFAULT 0.0"))
        if 'sac_code' not in srv_cols_m:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN sac_code TEXT"))
        if 'taxable_amount' not in srv_cols_m:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN taxable_amount REAL DEFAULT 0.0"))
        if 'total_gst' not in srv_cols_m:
            conn.execute(text("ALTER TABLE service_jobs ADD COLUMN total_gst REAL DEFAULT 0.0"))

    for ret_tbl in ('sales_return_master', 'purchase_return_master'):
        r_cols = [c['name'] for c in inspector.get_columns(ret_tbl)]
        with engine.begin() as conn:
            if 'gst_enabled' not in r_cols:
                conn.execute(text(f"ALTER TABLE {ret_tbl} ADD COLUMN gst_enabled INTEGER DEFAULT 0"))
            if 'gst_type' not in r_cols:
                conn.execute(text(f"ALTER TABLE {ret_tbl} ADD COLUMN gst_type TEXT DEFAULT 'CGST+SGST'"))
            if 'taxable_amount' not in r_cols:
                conn.execute(text(f"ALTER TABLE {ret_tbl} ADD COLUMN taxable_amount REAL DEFAULT 0.0"))
            if 'total_cgst' not in r_cols:
                conn.execute(text(f"ALTER TABLE {ret_tbl} ADD COLUMN total_cgst REAL DEFAULT 0.0"))
            if 'total_sgst' not in r_cols:
                conn.execute(text(f"ALTER TABLE {ret_tbl} ADD COLUMN total_sgst REAL DEFAULT 0.0"))
            if 'total_igst' not in r_cols:
                conn.execute(text(f"ALTER TABLE {ret_tbl} ADD COLUMN total_igst REAL DEFAULT 0.0"))
            if 'total_gst' not in r_cols:
                conn.execute(text(f"ALTER TABLE {ret_tbl} ADD COLUMN total_gst REAL DEFAULT 0.0"))

    # Extended Enterprise schema columns + performance indexes
    with engine.begin() as conn:
        for col, ddl in [("pan", "TEXT")]:
            if col not in [c['name'] for c in inspector.get_columns('customers')]:
                conn.execute(text(f"ALTER TABLE customers ADD COLUMN {col} {ddl}"))
        for col, ddl in [("pan", "TEXT"), ("credit_days", "INTEGER DEFAULT 0")]:
            if col not in [c['name'] for c in inspector.get_columns('suppliers')]:
                conn.execute(text(f"ALTER TABLE suppliers ADD COLUMN {col} {ddl}"))
        p_cols_ext = [c['name'] for c in inspector.get_columns('products')]
        for col, ddl in [
            ("gst_rate", "REAL DEFAULT 18.0"),
            ("max_stock_limit", "INTEGER DEFAULT 0"),
            ("reorder_qty", "INTEGER DEFAULT 0"),
            ("barcode", "TEXT"),
            ("is_service", "INTEGER DEFAULT 0"),
            ("sac_code", "TEXT"),
        ]:
            if col not in p_cols_ext:
                conn.execute(text(f"ALTER TABLE products ADD COLUMN {col} {ddl}"))
        pur_cols_ext = [c['name'] for c in inspector.get_columns('purchase_master')]
        for col, ddl in [("discount_amount", "REAL DEFAULT 0.0"), ("freight_charges", "REAL DEFAULT 0.0")]:
            if col not in pur_cols_ext:
                conn.execute(text(f"ALTER TABLE purchase_master ADD COLUMN {col} {ddl}"))
        sal_cols_ext = [c['name'] for c in inspector.get_columns('sales_master')]
        for col, ddl in [("invoice_discount", "REAL DEFAULT 0.0"), ("status", "TEXT DEFAULT 'Active'")]:
            if col not in sal_cols_ext:
                conn.execute(text(f"ALTER TABLE sales_master ADD COLUMN {col} {ddl}"))
        q_cols_ext = [c['name'] for c in inspector.get_columns('quotation_master')]
        if "discount" not in q_cols_ext:
            conn.execute(text("ALTER TABLE quotation_master ADD COLUMN discount REAL DEFAULT 0.0"))
        bt_cols_ext = [c['name'] for c in inspector.get_columns('bank_transactions')]
        for col, ddl in [("is_reconciled", "INTEGER DEFAULT 0"), ("cleared_date", "DATE"), ("bank_ref", "TEXT")]:
            if col not in bt_cols_ext:
                conn.execute(text(f"ALTER TABLE bank_transactions ADD COLUMN {col} {ddl}"))

        # Generic schema sync guard: ensure any newly-added model columns exist on pre-existing SQLite tables
        inspector = inspect(engine)
        existing_tbl_set = set(inspector.get_table_names())
        for tbl_name, tbl in Base.metadata.tables.items():
            if tbl_name not in existing_tbl_set:
                continue
            ex_cols = {c['name'] for c in inspector.get_columns(tbl_name)}
            for col in tbl.columns:
                if col.name in ex_cols:
                    continue
                t_up = str(col.type).upper()
                if "BOOL" in t_up:
                    sql_t = "INTEGER DEFAULT 0"
                elif "INT" in t_up:
                    sql_t = "INTEGER"
                elif "FLOAT" in t_up or "REAL" in t_up or "NUMERIC" in t_up:
                    sql_t = "REAL DEFAULT 0.0"
                elif "DATETIME" in t_up:
                    sql_t = "DATETIME"
                elif "DATE" in t_up:
                    sql_t = "DATE"
                else:
                    sql_t = "TEXT"
                conn.execute(text(f"ALTER TABLE {tbl_name} ADD COLUMN {col.name} {sql_t}"))

        inspector = inspect(engine)
        idx_specs = [
            ("sales_master", "date", "CREATE INDEX IF NOT EXISTS ix_sales_master_date ON sales_master(date)"),
            ("sales_master", "customer_id", "CREATE INDEX IF NOT EXISTS ix_sales_master_cust ON sales_master(customer_id)"),
            ("sales_items", "sales_id", "CREATE INDEX IF NOT EXISTS ix_sales_items_sid ON sales_items(sales_id)"),
            ("sales_items", "product_id", "CREATE INDEX IF NOT EXISTS ix_sales_items_pid ON sales_items(product_id)"),
            ("purchase_master", "date", "CREATE INDEX IF NOT EXISTS ix_purchase_master_date ON purchase_master(date)"),
            ("purchase_master", "supplier_id", "CREATE INDEX IF NOT EXISTS ix_purchase_master_supp ON purchase_master(supplier_id)"),
            ("purchase_items", "purchase_id", "CREATE INDEX IF NOT EXISTS ix_purchase_items_pid ON purchase_items(purchase_id)"),
            ("purchase_items", "product_id", "CREATE INDEX IF NOT EXISTS ix_purchase_items_prod ON purchase_items(product_id)"),
            ("payments", "date", "CREATE INDEX IF NOT EXISTS ix_payments_date ON payments(date)"),
            ("payments", "sales_id", "CREATE INDEX IF NOT EXISTS ix_payments_sales ON payments(sales_id)"),
            ("payments", "purchase_id", "CREATE INDEX IF NOT EXISTS ix_payments_pur ON payments(purchase_id)"),
            ("cash_transactions", "date", "CREATE INDEX IF NOT EXISTS ix_cash_tx_date ON cash_transactions(date)"),
            ("bank_transactions", "date", "CREATE INDEX IF NOT EXISTS ix_bank_tx_date ON bank_transactions(date)"),
            ("bank_transactions", "account_id", "CREATE INDEX IF NOT EXISTS ix_bank_tx_acc ON bank_transactions(account_id)"),
            ("journal_lines", "entry_id", "CREATE INDEX IF NOT EXISTS ix_jlines_entry ON journal_lines(entry_id)"),
            ("journal_lines", "account_id", "CREATE INDEX IF NOT EXISTS ix_jlines_acc ON journal_lines(account_id)"),
        ]
        _col_cache = {}
        for tbl, col, ddl in idx_specs:
            if tbl not in _col_cache:
                _col_cache[tbl] = [c['name'] for c in inspector.get_columns(tbl)] if tbl in inspector.get_table_names() else []
            if col in _col_cache[tbl]:
                conn.execute(text(ddl))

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

        # 11. Seed standard Chart of Accounts & Fiscal Year settings if empty
        from utils.accounting import ensure_default_accounts
        ensure_default_accounts(session)
        today = datetime.date.today()
        fy_start_year = today.year if today.month >= 4 else today.year - 1
        fy_defaults = {
            'fy_start_date': f"{fy_start_year}-04-01",
            'fy_end_date': f"{fy_start_year + 1}-03-31",
            'accounting_lock_date': '',
            'auto_backup_on_exit': 'true',
        }
        for fk, fv in fy_defaults.items():
            if not session.query(Setting).filter_by(key=fk).first():
                session.add(Setting(key=fk, value=fv))

        session.commit()
    except Exception as e:
        session.rollback()
        print(f"Error seeding DB: {e}")
    finally:
        session.close()

if __name__ == "__main__":
    init_db()
    print("Database initialized successfully.")
