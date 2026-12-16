# utils/permissions.py

MODULE_CATEGORIES = {
    "Dashboard": [
        ("dashboard", "Dashboard Overview", ["view"])
    ],
    "Master Data": [
        ("products", "Products Master", ["view", "add", "edit", "delete"]),
        ("categories", "Item Categories Master", ["view", "add", "edit", "delete"]),
        ("customers", "Customers Master", ["view", "add", "edit", "delete"]),
        ("suppliers", "Suppliers Master", ["view", "add", "edit", "delete"]),
        ("bank_accounts", "Bank Accounts Master", ["view", "add", "edit", "delete"])
    ],
    "Operations & Billing": [
        ("purchase", "Purchase Entry", ["view", "add", "edit", "delete"]),
        ("sales", "Sales Invoice", ["view", "add", "edit", "delete"]),
        ("quotations", "Quotations & Delivery Challans", ["view", "add", "edit", "delete"]),
        ("stock_adjustment", "Stock Audit & Reconciliation", ["view", "add"]),
        ("services", "Service Cards (Repair Center)", ["view", "add", "edit", "delete"]),
        ("payments", "Payments Ledger", ["view", "add", "edit", "delete"])
    ],
    "Expenses": [
        ("expenses", "Expenses Management", ["view", "add", "edit", "delete"])
    ],
    "Staff Management": [
        ("staff", "Staff & Payroll Management", ["view", "add", "edit", "delete"])
    ],
    "Analytics": [
        ("reports", "Reports & Financial Analysis", ["view"]),
        ("accounting", "Double-Entry Accounting & Statements", ["view", "add"]),
        ("audit_log", "System Audit Trail", ["view"])
    ],
    "System Administration": [
        ("settings", "Access Settings Page", ["view"]),
        ("system_configuration", "Shop Profile & Configuration", ["view", "edit"]),
        ("company_management", "Multi-Company Switch & Create", ["view", "add", "delete"]),
        ("user_management", "User Management & Roles", ["view", "add", "edit", "delete"]),
        ("backup_restore", "Database Backup & Restore", ["view", "edit"]),
        ("database_maintenance", "System Maintenance & Factory Reset", ["view", "edit"])
    ]
}

def get_all_module_keys():
    keys = []
    for cat, modules in MODULE_CATEGORIES.items():
        for mod_key, label, actions in modules:
            keys.append(mod_key)
    return keys

def get_default_admin_permissions():
    perms = {}
    for cat, modules in MODULE_CATEGORIES.items():
        for mod_key, label, actions in modules:
            perms[mod_key] = {act: True for act in actions}
    return perms

def has_permission(user_data, module_key, action='view'):
    if not user_data:
        return False
    role = user_data.get('role', '')
    if role in ['Administrator', 'Admin']:
        return True
    
    perms = user_data.get('permissions', {})
    if isinstance(perms, str):
        import json
        try:
            perms = json.loads(perms)
        except Exception:
            perms = {}
            
    mod_perms = perms.get(module_key, {})
    return bool(mod_perms.get(action, False))

NAV_PERMISSION_MAP = {
    0: [("dashboard", "view")],
    1: [("products", "view"), ("categories", "view"), ("customers", "view"), ("suppliers", "view"), ("bank_accounts", "view")],
    2: [("purchase", "view")],
    3: [("sales", "view")],
    4: [("services", "view")],
    5: [("payments", "view")],
    6: [("reports", "view"), ("accounting", "view"), ("audit_log", "view")],
    7: [("settings", "view"), ("system_configuration", "view"), ("user_management", "view"), ("backup_restore", "view"), ("database_maintenance", "view")],
    8: [("bank_accounts", "view"), ("payments", "view")],
    9: [("bank_accounts", "view"), ("payments", "view")],
    10: [("expenses", "view")],
    11: [("staff", "view")],
    12: [("purchase", "view")],
    13: [("quotations", "view")],
    14: [("stock_adjustment", "view")],
    15: [("products", "view"), ("stock_adjustment", "view")],
}


def can_access_nav_index(user_data, index):
    if not user_data:
        return False
    role = user_data.get('role', '')
    if role in ['Administrator', 'Admin']:
        return True
    reqs = NAV_PERMISSION_MAP.get(index, [])
    if not reqs:
        return True
    return any(has_permission(user_data, mod, act) for mod, act in reqs)


def enforce_ui_permissions(main_window):
    """
    Enforces UI permissions on the main window by hiding/disabling navigation buttons,
    sub-tabs, and operational buttons according to user_data permissions.
    """
    if not hasattr(main_window, 'user_data') or not main_window.user_data:
        return

    user = main_window.user_data
    role = user.get('role', '')
    is_admin = role in ['Administrator', 'Admin']

    # 1. Sidebar Navigation Buttons Mapping
    if hasattr(main_window, 'company_btn'):
        main_window.company_btn.setVisible(is_admin or has_permission(user, "company_management", "view"))

    if hasattr(main_window, 'nav_buttons'):
        for idx, btn in main_window.nav_buttons.items():
            if not is_admin:
                btn.setVisible(can_access_nav_index(user, idx))

    if hasattr(main_window, 'nav_groups'):
        for header_btn, container, group_btns in main_window.nav_groups:
            if is_admin:
                header_btn.setVisible(True)
            else:
                header_visible = any(b.isVisible() for b in group_btns)
                header_btn.setVisible(header_visible)
                if not header_visible:
                    container.setVisible(False)

    # 2. Masters Sub-tabs (0: Products, 1: Categories, 2: Brands, 3: Customers, 4: Suppliers, 5: Units, 6: Godowns)
    if hasattr(main_window, 'masters_view'):
        mv = main_window.masters_view
        if hasattr(mv, 'tabs'):
            can_prod = is_admin or has_permission(user, "products", "view")
            mv.tabs.setTabVisible(0, can_prod)
            mv.tabs.setTabVisible(1, is_admin or has_permission(user, "categories", "view") or can_prod)
            if mv.tabs.count() > 2:
                mv.tabs.setTabVisible(2, can_prod)  # Brands
            if mv.tabs.count() > 3:
                mv.tabs.setTabVisible(3, is_admin or has_permission(user, "customers", "view"))  # Customers
            if mv.tabs.count() > 4:
                mv.tabs.setTabVisible(4, is_admin or has_permission(user, "suppliers", "view"))  # Suppliers
            if mv.tabs.count() > 5:
                mv.tabs.setTabVisible(5, can_prod)  # Units
            if mv.tabs.count() > 6:
                mv.tabs.setTabVisible(6, can_prod)  # Godowns

    # 3. Bank & Cash Sub-tabs (Dashboard, Cash Drawer, Bank Passbook, Fund Transfer, Direct, Bank Accounts Master, BRS)
    if hasattr(main_window, 'bank_cash_view'):
        bcv = main_window.bank_cash_view
        if hasattr(bcv, 'tabs'):
            can_bank = is_admin or has_permission(user, "bank_accounts", "view")
            can_pay = is_admin or has_permission(user, "payments", "view")
            bcv.tabs.setTabVisible(0, can_bank or can_pay)  # Dashboard
            bcv.tabs.setTabVisible(1, can_pay)              # Cash Drawer
            bcv.tabs.setTabVisible(2, can_bank)             # Bank Passbook
            bcv.tabs.setTabVisible(3, can_bank or can_pay)  # Fund Transfer
            bcv.tabs.setTabVisible(4, can_pay)              # Direct Transactions
            if bcv.tabs.count() > 5:
                bcv.tabs.setTabVisible(5, can_bank)         # Bank Accounts Master
            if bcv.tabs.count() > 6:
                bcv.tabs.setTabVisible(6, can_bank)         # Bank Reconciliation (BRS)

    # 4. Reports & Accounting Sub-tabs
    if hasattr(main_window, 'reports_view') and hasattr(main_window.reports_view, 'tabs'):
        rv_tabs = main_window.reports_view.tabs
        can_rep = is_admin or has_permission(user, "reports", "view")
        can_acc = is_admin or has_permission(user, "accounting", "view")
        can_aud = is_admin or has_permission(user, "audit_log", "view")
        for attr_name, perm in [
            ('accounting_tab', can_acc),
            ('fin_stmt_tab', can_acc),
            ('audit_tab', can_aud),
        ]:
            tab_w = getattr(main_window.reports_view, attr_name, None)
            if tab_w is not None:
                idx = rv_tabs.indexOf(tab_w)
                if idx >= 0:
                    rv_tabs.setTabVisible(idx, perm)
        # Other standard report tabs
        for i in range(rv_tabs.count()):
            w = rv_tabs.widget(i)
            if w not in (
                getattr(main_window.reports_view, 'accounting_tab', None),
                getattr(main_window.reports_view, 'fin_stmt_tab', None),
                getattr(main_window.reports_view, 'audit_tab', None),
            ):
                rv_tabs.setTabVisible(i, can_rep)

    # 5. Settings Sub-tabs
    if hasattr(main_window, 'settings_view'):
        sv = main_window.settings_view
        if hasattr(sv, 'tabs'):
            if hasattr(sv, 'shop_tab'):
                idx = sv.tabs.indexOf(sv.shop_tab)
                if idx >= 0:
                    sv.tabs.setTabVisible(idx, is_admin or has_permission(user, "system_configuration", "view"))
            if hasattr(sv, 'user_mgmt_tab'):
                idx = sv.tabs.indexOf(sv.user_mgmt_tab)
                if idx >= 0:
                    sv.tabs.setTabVisible(idx, is_admin or has_permission(user, "user_management", "view"))
            if hasattr(sv, 'db_tab'):
                idx = sv.tabs.indexOf(sv.db_tab)
                if idx >= 0:
                    sv.tabs.setTabVisible(idx, is_admin or has_permission(user, "backup_restore", "view"))
            if hasattr(sv, 'feature_tab'):
                idx = sv.tabs.indexOf(sv.feature_tab)
                if idx >= 0:
                    sv.tabs.setTabVisible(idx, is_admin or has_permission(user, "database_maintenance", "view"))
            if hasattr(sv, 'license_tab'):
                idx = sv.tabs.indexOf(sv.license_tab)
                if idx >= 0:
                    sv.tabs.setTabVisible(idx, is_admin)
            if hasattr(sv, 'lang_dict_tab'):
                idx = sv.tabs.indexOf(sv.lang_dict_tab)
                if idx >= 0:
                    sv.tabs.setTabVisible(idx, is_admin or has_permission(user, "system_configuration", "view"))

    # 6. Action Buttons inside Master & Operational Views
    def enforce_crud_buttons(view, module_key):
        if not view: return
        can_add = is_admin or has_permission(user, module_key, "add")
        can_edit = is_admin or has_permission(user, module_key, "edit")
        can_del = is_admin or has_permission(user, module_key, "delete")

        for btn_name in ('add_btn', 'save_btn', 'new_btn'):
            if hasattr(view, btn_name):
                getattr(view, btn_name).setEnabled(can_add)
        for btn_name in ('edit_btn', 'update_btn'):
            if hasattr(view, btn_name):
                getattr(view, btn_name).setEnabled(can_edit)
        for btn_name in ('delete_btn', 'del_btn'):
            if hasattr(view, btn_name):
                getattr(view, btn_name).setEnabled(can_del)

    if hasattr(main_window, 'masters_view'):
        mv = main_window.masters_view
        enforce_crud_buttons(getattr(mv, 'products_view', None), "products")
        enforce_crud_buttons(getattr(mv, 'categories_view', None), "categories")
        enforce_crud_buttons(getattr(mv, 'brands_view', None), "products")
        enforce_crud_buttons(getattr(mv, 'customers_view', None), "customers")
        enforce_crud_buttons(getattr(mv, 'suppliers_view', None), "suppliers")
        enforce_crud_buttons(getattr(mv, 'units_view', None), "products")
        enforce_crud_buttons(getattr(mv, 'godowns_view', None), "products")
        enforce_crud_buttons(getattr(mv, 'bank_accounts_view', None), "bank_accounts")
    if hasattr(main_window, 'bank_cash_view'):
        bcv = main_window.bank_cash_view
        enforce_crud_buttons(getattr(bcv, 'bank_accounts_view', None), "bank_accounts")
    enforce_crud_buttons(getattr(main_window, 'purchase_view', None), "purchase")
    enforce_crud_buttons(getattr(main_window, 'po_view', None), "purchase")
    enforce_crud_buttons(getattr(main_window, 'sales_view', None), "sales")
    enforce_crud_buttons(getattr(main_window, 'quotations_view', None), "quotations")
    enforce_crud_buttons(getattr(main_window, 'stock_adjustment_view', None), "stock_adjustment")
    enforce_crud_buttons(getattr(main_window, 'service_view', None), "services")
    enforce_crud_buttons(getattr(main_window, 'payments_view', None), "payments")
    enforce_crud_buttons(getattr(main_window, 'expenses_view', None), "expenses")
    enforce_crud_buttons(getattr(main_window, 'staff_view', None), "staff")
