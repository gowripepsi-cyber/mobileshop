# Complete Accounts & Inventory Software — Module & Functionality Audit Report

**Project:** Inventory & Accounting Management System (`d:\mobileshop`)  
**Architecture:** Desktop Application — Python 3.15 + PySide6 (Qt Widgets) + SQLAlchemy ORM + Local Multi-Company SQLite (`inventory.db` + `companies/*.db`) + ReportLab PDF + Pandas/XlsxWriter Excel  
**Audit Type:** Read-Only Static Code Trace, Schema Inspection & Non-Destructive Runtime Verification  
**Audit Date:** 2026-12-16  

---

## Section 1 – Executive Summary

The codebase implements an offline desktop ERP tailored for mobile, electronics, repair/service, and retail shops with multi-company SQLite database switching, PySide6 UI navigation across 15 main stacked views, GST billing (inclusive/exclusive), Indian number formatting, multi-godown tracking, double-entry journal tables, and ReportLab/Excel document exports.

However, a deep end-to-end audit from UI to SQLAlchemy models, business logic, and live database state shows that **the system is NOT ready for production Enterprise accounting or statutory GST filing without immediate remediation**. While a rich database schema (`49` tables) and UI surface exist, several core operational flows suffer from **blocking runtime crashes (`KeyError`, `NameError`, `AttributeError`, `InvalidRequestError`), split-brain accounting between the General Ledger and operational tables, bank/cash balance desyncs, invalid GSTN JSON output, and UI-only RBAC permissions**.

### Key Maturity Findings
1. **Runtime Crashes in Core Billing Workflows:**
   - **Purchase Entry (`ui/inventory/purchase.py`)** crashes with `KeyError: 'taxable_amount'` inside `_recalc_line_fields` (`:1078-1079`) and swaps `(round_off, final_total)` inside `_compute_purchase_totals` (`:1266`).
   - **Sales Return (`ui/sales/sales_return.py`)** crashes with `NameError: generate_sales_return_pdf` after commit (`:1009, 1311`) and `NameError: sn_val` on delete (`:1368`).
   - **Purchase Return (`ui/inventory/purchase_return.py`)** crashes with `NameError: p_code` in `view_details` (`:1191`).
   - **Customer Collections (`ui/payments/payments.py`)** crashes with `AttributeError: ServiceJob.advance_amount` (`:2230, 2417`) whenever loading customers with pending repair jobs.
   - **Purchase Order (`ui/inventory/purchase_order.py`)** crashes with SQLAlchemy `InvalidRequestError` when filtering by category (`category_id` at `:789`).
2. **Split-Brain Double-Entry Architecture:**
   - Only `compute_trial_balance` reads `journal_entries` / `journal_lines`. `compute_profit_and_loss`, `compute_balance_sheet`, `compute_aging_report`, `DashboardView`, and `ReportsView` Cash/Bank ledgers query operational tables directly.
   - `ServiceJob`, `FundTransfer`, `DirectTransaction`, `MoneyTransfer`, `ExistingStockMaster`, and `BankAccount` opening balances post **zero** GL entries (`service_jobs`: `17` rows in `inventory.db` vs `0` GL vouchers).
   - `ExpensesView` and `StaffView` write `BankTransaction` rows without updating `BankAccount.balance`, and `PaymentsView.delete_fund_transfer_record` corrupts source bank balances.
3. **UI-Only Security & Cleartext Secrets:**
   - `has_permission()` (`utils/permissions.py`) is never enforced outside UI tab/button hiding; keyboard shortcuts (`Ctrl+N`, `Ctrl+Shift+P..G`, `Ctrl+Alt+1..8`) and Dashboard drill-downs bypass hidden tabs, and `MastersView` tab indices in `permissions.py` are shifted off-by-one.
   - `"Remember login credentials"` writes plaintext passwords (`'remembered_password'`) to `settings`; Ed25519 signing private keys and vendor credentials exist inside client source code.

---

## Section 2 – Module-wise Audit

> **Status Legend:** `FULLY IMPLEMENTED` | `PARTIALLY IMPLEMENTED` | `UI ONLY` | `BACKEND ONLY` | `NOT IMPLEMENTED` | `NEEDS VERIFICATION`

### Module A. Dashboard (`ui/dashboard.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| A. Dashboard | Sales summary | Yes (`DashboardView` KPI card) | SQLAlchemy query (`:257`) | `sales_master` | Sums GST-inclusive `total_amount` for today; excludes today's `SalesReturnMaster` | PARTIALLY IMPLEMENTED |
| A. Dashboard | Purchase summary | Yes (`DashboardView` KPI card) | SQLAlchemy query (`:267`) | `purchase_master` | Sums today's `PurchaseMaster.total_amount`; excludes `PurchaseReturnMaster` | PARTIALLY IMPLEMENTED |
| A. Dashboard | Cash and bank balances | Yes (`DashboardView` KPI cards + Bank & Cash table) | SQLAlchemy queries (`:272-298`) | `cash_transactions`, `bank_accounts` | Displays live totals; Bank card trusts cached `BankAccount.balance` rather than ledger sums | PARTIALLY IMPLEMENTED |
| A. Dashboard | Receivables and payables | Yes (KPI cards + click-to-navigate) | SQLAlchemy queries (`:276-282`) | `customers`, `suppliers` | Sums `outstanding_balance`; excludes `ServiceJob` receivables & allows Service corruption | PARTIALLY IMPLEMENTED |
| A. Dashboard | Stock valuation | No | No (`compute_balance_sheet` only) | `products` | Not displayed on Dashboard | NOT IMPLEMENTED |
| A. Dashboard | Low-stock alerts | Yes (Table + startup modal + PDF + PO trigger) | Queries (`:300-350`), `main_window.py:610` | `products` | Operational alerts via `Product.low_stock_limit`; uses `Qt.yellow` low-contrast text (`:314`) | PARTIALLY IMPLEMENTED |
| A. Dashboard | Profit and loss summary | No | No (`ReportsView` only) | Operational/GL | No P&L summary KPI or card on Dashboard | NOT IMPLEMENTED |
| A. Dashboard | Monthly and yearly performance | No | No | `sales_master` | No monthly/yearly comparisons or trend cards | NOT IMPLEMENTED |
| A. Dashboard | Business analytics | No charts/graphs | Global search exists (`:410+`) | Indexed partial queries | No charts, top-products, or margin analytics; global search bypasses RBAC | NOT IMPLEMENTED |

### Module B. Master Management (`ui/masters/*.py`, `utils/accounting.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| B. Master Management | Products and services | Products UI (`products.py`); Services in `ServiceJob` (`jobs.py`) | CRUD in `products.py` | `products`, `service_jobs` | Product CRUD works, lacks duplicate name & safe-delete FK check; no Service items inside `Product` | PARTIALLY IMPLEMENTED |
| B. Master Management | Product categories | `categories.py` & `products.py` (`ItemAttributesManagerDialog`) | Duplicate check + cascade rename | `categories`, `products` | Duplicated delete logic: `categories.py:261` reassigns to `'General'`, `products.py:286` to `'Phones'` | PARTIALLY IMPLEMENTED |
| B. Master Management | Brands | `brands.py` & `products.py` | Duplicate check + cascade rename | `brands`, `models` | `ProductDialog` merges brand & model string into one combo (`products.py:1144`) | PARTIALLY IMPLEMENTED |
| B. Master Management | Units of measurement | `units.py` (`UnitsView`) | CRUD + `sub_unit_id` delete guard | `units` | Works with duplicate check and sub-unit deletion block (`units.py:414`) | FULLY IMPLEMENTED |
| B. Master Management | Unit conversion | `UnitDialog` + `utils/unit_converter.py` | `calculate_base_qty`, `check_circular_unit_reference` | `units`, `products` | Circular guard works; conversion skipped in PO, manual Purchase Return, Quotation conversion, Stock Adjustment | PARTIALLY IMPLEMENTED |
| B. Master Management | HSN/SAC codes | `ProductDialog.hsn_input`, `BillingDialog.sac_code_input` | Optional text persistence | `products.hsn_code`, `service_jobs.sac_code` | Unvalidated optional text; no Product `sac_code` | PARTIALLY IMPLEMENTED |
| B. Master Management | GST tax rates | Billing-time dropdown (`0/5/12/18/28%`) | Per-line invoice calculation | `sales_items.gst_rate`, `purchase_items.gst_rate` | No `gst_rate` column on `Product` master (`getattr(..., 'gst_rate', 18.0)` fallback) | PARTIALLY IMPLEMENTED |
| B. Master Management | Customers | `customers.py` (`CustomersView`) | CRUD (`CustomerDialog`) | `customers` | Missing duplicate mobile check, GSTIN regex/checksum validation, safe-delete check; `credit_days` unused | PARTIALLY IMPLEMENTED |
| B. Master Management | Suppliers | `suppliers.py` (`SuppliersView`) | CRUD + bank/UPI/GST fields | `suppliers` | Missing GSTIN validation, duplicate check, safe-delete check, credit terms | PARTIALLY IMPLEMENTED |
| B. Master Management | Chart of accounts | `accounting_tabs.py` (`AccountingTab`) | `ensure_default_accounts`, `open_add_account` | `accounts` | Seeds 16 accounts; `open_add_account` (`:674`) uses type `'Income'` vs seeded `'Revenue'` | PARTIALLY IMPLEMENTED |
| B. Master Management | Account groups | `Account.parent_name` column only | Read/displayed nowhere | `accounts.parent_name` | Flat string attribute only; no account group hierarchy/rollups or group CRUD | NOT IMPLEMENTED |
| B. Master Management | Warehouses and branches | `godowns.py` (`GodownsView`) | Warehouse CRUD + `GodownStock > 0` check | `godowns`, `godown_stocks` | Multi-godown warehouse stock works; no branch-level accounting/GSTIN; `set_as_default` lacks UI button | PARTIALLY IMPLEMENTED |

### Module C. Inventory Management (`ui/inventory/*.py`, `ui/masters/godowns.py`, `utils/unit_converter.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| C. Inventory Management | Opening stock | `existing_stock.py` (`ExistingStockView`) | Manual + CSV/Excel import + revert | `existing_stock_master`, `existing_stock_items` | Updates physical & godown stock, **posts 0 GL entries**, skips `validate_period_open`, revert skips godown check | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Stock inward and outward | Purchase, Sales, Returns, Existing Stock, Adjustments, Transfers | ORM updates on save/delete | `products`, `godown_stocks` | Operational updates work in Sales/ExistingStock, broken in Purchase/Returns/Service godowns | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Stock adjustments | `stock_adjustment.py` (`StockAdjustmentView`) | `post_stock_adjustment_voucher` + audit log | `stock_adjustments`, `stock_adjustment_items` | Negative clamp (`max(0.0, ...)` at `:303` & `database.py:496`) desyncs stock from GL variance; base units only | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Stock transfers | `godowns.py` (`GodownTransferDialog`) | `adjust_godown_stock` | `godown_transfers`, `godown_transfer_items` | Transfers work on `GodownStock`; missing transfer history/revert UI, period lock, audit log, `ProductSerial.godown_id` move | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Stock ledger | No | No | No `stock_ledger` table | No unified item-wise inward/outward running-balance stock ledger view | NOT IMPLEMENTED |
| C. Inventory Management | Stock summary | Split across `ProductsView` & `GodownsView` | `get_location_stock`, `get_shop_stock` | `products`, `godown_stocks` | No unified multi-warehouse stock valuation summary screen or export | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Physical stock verification | `stock_adjustment.py` (`StockAdjustmentView`) | System vs physical count diff + GL | `stock_adjustments`, `stock_adjustment_items` | Works for single-item entry; lacks bulk sheet/scanner physical count workflow | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Minimum and maximum stock levels | `low_stock_limit` only (`products.py`, `settings.py`) | `Product.@validates` | `products.low_stock_limit` | Minimum threshold implemented; **maximum stock limit does not exist** | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Reorder alerts | Dashboard low-stock table + startup alert + PO autofill | `PurchaseOrderDialog.load_low_stock_items` | `products.low_stock_limit` | Alerts work; PO autofill lacks `reorder_qty` and crashes on fractional `stock_qty` (`purchase_order.py:548`) | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Batch management | No (`ProductSerial` is per-unit serial only) | No | No batch/lot tables | Completely absent | NOT IMPLEMENTED |
| C. Inventory Management | Expiry management | Text reason `"Expiry"` in `StockAdjustmentView`; unused `warranty_expiry` column | None | `product_serials.warranty_expiry` (unused) | No expiry dates on products/lots or expiry alerts | NOT IMPLEMENTED |
| C. Inventory Management | Multiple warehouses | `GodownsView` + godown combos in Purchase/Sales/ExistingStock | `adjust_godown_stock`, `get_location_stock` | `godowns`, `godown_stocks` | Omitted in Service parts, manual Purchase Return, and Purchase Edit/Delete stock validation | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Barcode management | Code128 PDF sheet (`products.py:1469`); `returnPressed` lookup | `generate_barcode_labels_pdf` (`pdf_generator.py`) | `products.product_code` | Label printing works (minus XML escaping); no dedicated `barcode` column or PO scanner `_skip_enter_nav` | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Inventory valuation (FIFO / Weighted Avg) | Profitability report (`reports.py:84`) + Balance Sheet (`accounting.py:478`) | On-the-fly FIFO in Reports; latest `purchase_price` in BS | `products`, `purchase_items` | Balance Sheet uses `purchase_price * stock_qty`; Reports FIFO ignores `ExistingStockItem` & `base_qty`; no weighted average | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Negative stock control | `SalesView` blocks insufficient location stock | `@validates('stock_qty')` on `Product` & `GodownStock` | `products`, `godown_stocks` | Bypassed by `max(0.0, ...)` clamps in `database.py:496` & `stock_adjustment.py:303`; not checked per godown on Purchase edit/delete | PARTIALLY IMPLEMENTED |
| C. Inventory Management | Stock movement history | Product Drill-Down in Reports (`reports.py:2700+`), Adjustment History | Queries `PurchaseItem`/`SalesItem` only | No unified ledger | Excludes transfers, returns, service parts, and adjustments in one chronological movement timeline | PARTIALLY IMPLEMENTED |

### Module D. Sales Management (`ui/sales/*.py`, `ui/services/jobs.py`, `utils/formatters.py`, `utils/pdf_generator.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| D. Sales Management | Quotations | `quotations.py` (`QuotationsView`) | `generate_quotation_pdf`, `convert_to_sale` | `quotation_master`, `quotation_items` | Saves/prints Quotations & Proformas; discount & IGST dropped; `convert_to_sale` breaks `base_qty` | PARTIALLY IMPLEMENTED |
| D. Sales Management | Sales orders | No | No | No | Not implemented | NOT IMPLEMENTED |
| D. Sales Management | Sales invoices | `sales.py` (`SalesView`) | `save_sales_invoice`, `post_sale_voucher`, `record_audit_log` | `sales_master`, `sales_items` | Core billing, GST, godown stock, PDF & GL work; edit double-counts linked `Payment`s (`C6`) | PARTIALLY IMPLEMENTED |
| D. Sales Management | Retail billing | `SalesView` (`sales.py`) | Default cash customer `"Mr/Mss customer"` + POS mode | `sales_master` | Works cleanly; `'thermal'` copy preference resets to `'both'` after save (`sales.py:920`) | PARTIALLY IMPLEMENTED |
| D. Sales Management | Cash sales | `SalesView` (`Cash` mode) | Creates `CashTransaction('in')`, posts GL `1001` | `sales_master`, `cash_transactions` | Functional | FULLY IMPLEMENTED |
| D. Sales Management | Credit sales | `SalesView` (partial/0 paid + `credit_limit` check) | Updates `Customer.outstanding_balance`, GL `1100` | `sales_master`, `customers` | Works with credit limit prompt (`Yes/No`); `credit_days` unenforced | PARTIALLY IMPLEMENTED |
| D. Sales Management | Sales returns | `sales_return.py` (`SalesReturnEntryWidget`) | `post_sales_return_voucher`, stock restoration | `sales_return_master`, `sales_return_items` | **Broken**: `save_sales_return` crashes post-commit (`NameError: generate_sales_return_pdf`); `delete_return` crashes (`NameError: sn_val`); no cumulative cap; `QSpinBox` breaks float qty | PARTIALLY IMPLEMENTED |
| D. Sales Management | Credit notes | Same module (`SalesReturnEntryWidget`, GSTR-1 CDNR) | Aggregates `SalesReturnMaster` in `build_gst_compliance_data` | `sales_return_master` | Crashes on PDF print (`NameError`); doesn't reduce `SalesMaster.balance_receivable` | PARTIALLY IMPLEMENTED |
| D. Sales Management | Discounts | Item `discount` field hidden (`sales.py:324`) | `calculate_gst_line(..., discount=...)` | `sales_items.discount` | No invoice-level discount on `SalesMaster`; hidden in `SalesView` & `QuotationsView` save drops discount | PARTIALLY IMPLEMENTED |
| D. Sales Management | Inclusive and exclusive GST | `tax_mode_combo` in `SalesView` & `QuotationsView` | `calculate_gst_line` (`utils/formatters.py:22`) | `sales_master.tax_mode` | `Decimal ROUND_HALF_UP` accurate in `SalesView`; `SalesReturn` assumes inclusive only | PARTIALLY IMPLEMENTED |
| D. Sales Management | CGST, SGST and IGST | `gst_type_combo` in `SalesView` | Auto-switches by state code + `gst_type` | `sales_master`, `sales_items` | Works in `SalesView`; `QuotationsView` & `BillingDialog` lack IGST support | PARTIALLY IMPLEMENTED |
| D. Sales Management | Multiple payment methods | `Cash` / `Bank` combo (`payments.py`, `sales.py`, `jobs.py`) | `CashTransaction` / `BankTransaction` | `payments`, `bank_accounts` | Supported; split-tender (Cash + Bank on single bill) not supported; missing null Bank check crashes | PARTIALLY IMPLEMENTED |
| D. Sales Management | Partial payments | `paid_input` + `PaymentsView` collections | Updates `paid_amount` / `balance_receivable` | `sales_master`, `payments` | Works on collection, **corrupted if invoice is subsequently edited** (`sales.py:1674`) | PARTIALLY IMPLEMENTED |
| D. Sales Management | Advance receipts | `JobCardDialog` advance only; `"General Outstanding"` in Payments | Creates `Payment` / negative balance | `payments`, `service_jobs.advance_payment` | Advances attach to customer `id=1` in new Job (`jobs.py:728`); no Sales advance receipt / adjustment allocation | PARTIALLY IMPLEMENTED |
| D. Sales Management | Invoice cancellation | Delete only (`delete_sales_invoice`, no Void/Cancel status) | Reverts stock/balance, deletes `SalesMaster` | `sales_master` | Leaves orphan `Payment` JVs (`sales.py:2329`); doesn't block deleting invoiced returns; no status-based cancellation | PARTIALLY IMPLEMENTED |
| D. Sales Management | Invoice printing | A4 Tally PDF (`Original`/`Duplicate`/`Both`) + `80mm Thermal POS` | `generate_sales_pdf`, `generate_thermal_sales_pdf` | `Setting` (`sales_pdf_copies`) | A4 Tally PDF matches DB; thermal PDF fails on XML `&`/`<` & preference not persisted; Return PDF crashes (`NameError`) | PARTIALLY IMPLEMENTED |
| D. Sales Management | Delivery challan | `doc_type_combo = "Delivery Challan"` in `QuotationsView` | `save_quotation`, `generate_quotation_pdf` | `quotation_master` (`doc_type`) | Prints document only; **does NOT deduct or reserve inventory stock** (`quotations.py:266-371`) | PARTIALLY IMPLEMENTED |

### Module E. Purchase Management (`ui/inventory/*.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| E. Purchase Management | Purchase enquiries | No | No | No | Not implemented | NOT IMPLEMENTED |
| E. Purchase Management | Purchase orders | `PurchaseOrderDialog` (`purchase_order.py`) | CRUD + PDF + `convert_po_to_purchase` | `purchase_order_master`, `purchase_order_items` | Category filter crashes (`category_id` bug); fractional stock crashes `QSpinBox`; `base_qty` dropped on conversion | PARTIALLY IMPLEMENTED |
| E. Purchase Management | Goods Received Notes (GRN) | No | No | No | Not implemented (stock enters directly via Purchase Bill) | NOT IMPLEMENTED |
| E. Purchase Management | Purchase invoices | `PurchaseView` (`purchase.py`) | `save_purchase`, `post_purchase_voucher` | `purchase_master`, `purchase_items` | **Broken**: `_recalc_line_fields` raises `KeyError`; `_compute_purchase_totals` swaps `(total, round_off)`; IGST unsupported | PARTIALLY IMPLEMENTED |
| E. Purchase Management | Purchase returns | `PurchaseReturnEntryWidget` / `History` (`purchase_return.py`) | `save_purchase_return`, `post_purchase_return_voucher` | `purchase_return_master`, `purchase_return_items` | `view_details` crashes (`NameError: p_code`); omits item GST/units/godown/serials; inclusive tax doubled | PARTIALLY IMPLEMENTED |
| E. Purchase Management | Debit notes | Same module (`PurchaseReturnEntryWidget`, GSTR-2) | PDF (`generate_purchase_return_pdf`) + GL + GSTR-2 | `purchase_return_master` | Hardcodes 18% slab in `build_gst_compliance_data`; does not reduce `PurchaseMaster.balance_payable` | PARTIALLY IMPLEMENTED |
| E. Purchase Management | Supplier price management | No supplier-specific price lists | Updates `Product.purchase_price` globally on purchase | `products.purchase_price` | No supplier rate history, MOQ, or supplier catalog mapping | NOT IMPLEMENTED |
| E. Purchase Management | Purchase discounts | No | No | No columns on `PurchaseMaster`/`PurchaseItem` | Not implemented | NOT IMPLEMENTED |
| E. Purchase Management | Freight and additional charges | No | No | No columns on `PurchaseMaster` | Not implemented | NOT IMPLEMENTED |
| E. Purchase Management | GST input tax | `PurchaseView` GST checkbox (`CGST+SGST` only) | Hardcodes `total_igst=0.0` | `purchase_master`, `purchase_items` | Broken by `KeyError` (`:1078`); interstate IGST ITC impossible | PARTIALLY IMPLEMENTED |
| E. Purchase Management | Partial payments | `paid_input` + `PaymentsView` | Updates `balance_payable`, GL `2001` | `purchase_master`, `payments` | Works on collection; **double-counted if Purchase Bill is subsequently edited** | PARTIALLY IMPLEMENTED |
| E. Purchase Management | Advance payments | `"General Outstanding"` in `PaymentsView` | Reducts `supplier.outstanding_balance` | `payments`, `suppliers` | Creates negative `outstanding_balance`; wiped by `max(0.0, ...)` on Balance Sheet; no bill adjustment UI | PARTIALLY IMPLEMENTED |

### Module F. Accounting Management (`utils/accounting.py`, `ui/reports/accounting_tabs.py`, `ui/reports/reports.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| F. Accounting Management | Double-entry bookkeeping | `AccountingTab` + `ManualJournalDialog` | `post_journal_voucher`, `post_*_voucher` | `accounts`, `journal_entries`, `journal_lines` | Enforces `abs(Dr-Cr) <= 0.05` on posted entries, **but** Sales (`COGS` missing), Purchase (`5001` vs `1200` conflict), ServiceJob, Transfers, DirectTx, MoneyTransfer, ExistingStock are omitted/inconsistent | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Chart of accounts | `AccountingTab` COA table + `Add Ledger Account` | `ensure_default_accounts` (16 accounts) | `accounts` | Seeds system accounts; custom accounts use `'Income'` type vs `'Revenue'`; no edit/delete | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Account groups | No UI | `Account.parent_name` only | `accounts` | Not implemented functionally | NOT IMPLEMENTED |
| F. Accounting Management | Journal vouchers | `ManualJournalDialog` + `AccountingTab` | `post_journal_voucher` | `journal_entries`, `journal_lines` | Manual vouchers work, **but are ignored by P&L and Balance Sheet** (`compute_*` bypass GL) | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Payment vouchers | `PaymentsView` (`save_supplier_payment`) + Expense/Salary | `post_payment_voucher`, `post_expense_voucher`, `post_salary_voucher` | `payments`, `journal_entries` | `Expense` & `Salary` don't update `BankAccount.balance`; orphan JVs left on Sale/Purchase/Job/Staff delete | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Receipt vouchers | `PaymentsView` (`save_customer_collection`) | `post_payment_voucher` | `payments`, `journal_entries` | Service `Job` receipts credit `1100` unbacked (`no ServiceJob debit`); `JobCardDialog`/installments omit GL voucher | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Contra vouchers | Type option `"Contra"` in `ManualJournalDialog`; `FundTransfer` UI | `ManualJournalDialog` posts GL; `FundTransfer` does NOT | `journal_entries`, `fund_transfers` | `FundTransfer` between Cash/Bank does not auto-post Contra GL entry; `PaymentsView.delete_fund_transfer_record` corrupts bank balance | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Debit notes | `PurchaseReturnEntryWidget` | `post_purchase_return_voucher` | `purchase_return_master`, `journal_entries` | Posts GL, but crashes on `view_details` and misreports GSTR-2 | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Credit notes | `SalesReturnEntryWidget` | `post_sales_return_voucher` | `sales_return_master`, `journal_entries` | Posts GL, but crashes on PDF print (`NameError`) & delete (`NameError`) | PARTIALLY IMPLEMENTED |
| F. Accounting Management | General ledger | `AccountingTab` (COA + last 250 vouchers) | Queries `JournalEntry`, `JournalLine` | `journal_entries`, `journal_lines` | Missing account-wise GL ledger drill-down (opening/running balance per `Account`) and date/account filters | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Customer ledger | `ReportsView` Receivables Breakup + `LedgerBreakupDialog` | Queries invoices, returns, payments | `sales_master`, `payments`, `customers` | **Double-counts invoice-linked payments** (`s.paid_amount` AND `Payment.amount`), hiding gap as `"OPENING"` row; excludes `ServiceJob` properly | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Supplier ledger | `ReportsView` Payables Breakup + `LedgerBreakupDialog` | Queries purchases, returns, payments | `purchase_master`, `payments`, `suppliers` | **Double-counts bill-linked payments** (`p.paid_amount` AND `Payment.amount`), creating bogus `"OPENING"` offset | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Cash book | `ReportsView` Tab 0 + `BankCashView` Tab 1 | Queries `CashTransaction` | `cash_transactions` | `ReportsView` lacks date range filter; `BankCashView` limits to 200 & has translation filter bug; negative cash permitted | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Bank book | `ReportsView` Tab 0 + `BankCashView` Tab 2 | Queries `BankTransaction` | `bank_transactions`, `bank_accounts` | Desyncs from `BankAccount.balance` on Expense/Salary/FundTransfer delete; lacks custom date picker in `BankCashView` | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Day book | No | No | Operational/GL | Not implemented (no unified chronological all-vouchers Day Book) | NOT IMPLEMENTED |
| F. Accounting Management | Opening balances | `Account.opening_balance`, `Customer`/`Supplier.outstanding_balance`, `ExistingStock` | `compute_trial_balance` uses `Account.opening_balance` | `accounts`, `customers`, `suppliers`, `bank_accounts` | Opening balances set on `Customer`, `Supplier`, `BankAccount`, and `ExistingStock` do **not** sync to GL `accounts`; `BalanceSheet` ignores `Account.opening_balance` | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Trial balance | `FinancialStatementsTab` Tab 0 | `compute_trial_balance` | `accounts`, `journal_lines` | UI puts Closing Dr/Cr in columns titled `"Period Dr"`/`"Period Cr"` (`:826`); unreliable because Sales COGS & Services/Transfers omit GL | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Financial year management | `SettingsView` (`fy_start_date`, `fy_end_date`, `accounting_lock_date`) | `validate_period_open` | `settings` | Period lock enforced in most modules (bypassed in `BankCashView`, `MoneyTransfer`, `ExistingStock`, `JobCardDialog`); `fy_start_date`/`fy_end_date` unused everywhere | PARTIALLY IMPLEMENTED |
| F. Accounting Management | Closing entries | No | No | No | No FY close / retained earnings transfer / opening carry-forward workflow | NOT IMPLEMENTED |

### Module G. Expense and Income Management (`ui/expenses/expenses_view.py`, `ui/staff/staff_view.py`, `ui/banking/bank_cash_view.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| G. Expense and Income | Daily expenses | `ExpensesView` (`expenses_view.py`) | `ExpenseDialog.save_expense`, `post_expense_voucher` | `expenses`, `expense_categories` | Works for Cash, **breaks `BankAccount.balance` for Bank** (never deducts/reverts); overlaps with `DirectTransaction` | PARTIALLY IMPLEMENTED |
| G. Expense and Income | Recurring expenses | No | No | No | Not implemented | NOT IMPLEMENTED |
| G. Expense and Income | Salary expenses | `StaffView` (`staff_view.py`) | `SalaryPaymentDialog.save_payout`, `post_salary_voucher` | `staff`, `staff_attendance`, `staff_salary_payments` | Attendance & salary slips work; **breaks `BankAccount.balance` for Bank**; no edit; Advances expensed immediately | PARTIALLY IMPLEMENTED |
| G. Expense and Income | Rent and electricity | Seeded `ExpenseCategory` items (`Shop Rent`, `Electricity & Utilities`) | Handled via `ExpensesView` | `expense_categories` | Supported as standard `ExpenseCategory` records (`database.py:1100+`) | PARTIALLY IMPLEMENTED |
| G. Expense and Income | Transportation expenses | Supported only if manually added as `ExpenseCategory` | `ExpensesView` | `expenses` | Not seeded as default category; no freight on purchases | PARTIALLY IMPLEMENTED |
| G. Expense and Income | Other income | `BankCashView` Tab 4 / `PaymentsView` Tab 5 (`DirectTransaction`); `MoneyTransfer` fee | `DirectTransaction`, `MoneyTransfer.service_charge` | `direct_transactions`, `money_transfers` | `DirectTransaction('deposit')` includes capital injections inside P&L `other_income` (`accounting.py:418`); `MoneyTransfer.service_charge` missing from GL & P&L | PARTIALLY IMPLEMENTED |
| G. Expense and Income | Expense categories | `ExpensesView` Tab 2 (`setup_categories_tab`) | Full CRUD + delete guard if expenses exist | `expense_categories` | Clean CRUD and deletion validation | FULLY IMPLEMENTED |
| G. Expense and Income | Cash and bank transactions | Split across `BankCashView`, `PaymentsView`, `ExpensesView`, `StaffView` | `CashTransaction`, `BankTransaction` | `cash_transactions`, `bank_transactions` | `MoneyTransfer` & `DirectTransaction` collide on `source_type='direct'`; `Expenses`/`Staff` skip `BankAccount.balance` | PARTIALLY IMPLEMENTED |

### Module H. Customer and Supplier Management (`ui/masters/customers.py`, `suppliers.py`, `ui/payments/payments.py`, `ui/reports/reports.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| H. Customer and Supplier | Customer registration | `CustomerDialog` (`customers.py`) | Saves `Customer` | `customers` | Missing duplicate mobile & GSTIN validation | PARTIALLY IMPLEMENTED |
| H. Customer and Supplier | Supplier registration | `SupplierDialog` (`suppliers.py`) | Saves `Supplier` + bank/UPI/GST | `suppliers` | Missing duplicate mobile & GSTIN checksum validation | PARTIALLY IMPLEMENTED |
| H. Customer and Supplier | GSTIN and PAN | GSTIN field exists on `Customer`/`Supplier`/`Shop`; PAN absent | `suppliers.py` uppercases GSTIN | `customers.gst`, `suppliers.gst` | No GSTIN format/checksum check; **no PAN field anywhere** | PARTIALLY IMPLEMENTED |
| H. Customer and Supplier | Credit limits | `CustomerDialog.credit_limit_input` (`customers.py:30`) | Soft Yes/No override dialog (`sales.py:1627`) | `customers.credit_limit` | Override requires no admin permission/PIN or audit log | PARTIALLY IMPLEMENTED |
| H. Customer and Supplier | Payment terms | `CustomerDialog.credit_days_input` (`customers.py:32`); `mode_of_payment` text in Sales | `credit_days` persisted on DB only | `customers.credit_days` | **`credit_days` is dead weight — never checked in Sales, Ageing, or Alerts**; no Supplier credit terms | PARTIALLY IMPLEMENTED |
| H. Customer and Supplier | Outstanding balances | Shown in Masters, Dashboard, Payments, Reports | Incremental `+=`/`-=` on `outstanding_balance` | `customers`, `suppliers` | Corrupted by Service Jobs (`C5`) and not protected from deleted-party orphans | PARTIALLY IMPLEMENTED |
| H. Customer and Supplier | Advance balances | No dedicated field; negative `outstanding_balance` / `ServiceJob.advance_payment` | Unlinked `Payment` | `payments` | Clamped away (`max(0.0, ...)`) in Balance Sheet (`accounting.py:475`); no advance settlement UI | PARTIALLY IMPLEMENTED |
| H. Customer and Supplier | Part payments | `PaymentsView` (`save_customer_collection`, `save_supplier_payment`) + `BillingDialog` | Updates invoice/bill/job balances & `Payment` | `payments`, `sales_master`, `purchase_master` | Crashes on customers with pending `ServiceJob` (`advance_amount` `AttributeError`); invoice edit double-counts | PARTIALLY IMPLEMENTED |
| H. Customer and Supplier | Customer statements | `ReportsView` Receivables Breakup + `LedgerBreakupDialog` + PDF | `generate_customer_statement_pdf` | `sales_master`, `payments`, `sales_return_master` | Double-counts invoice-linked payments; omits `ServiceJob`; `statements/` leaks across companies | PARTIALLY IMPLEMENTED |
| H. Customer and Supplier | Supplier statements | `ReportsView` Payables Breakup + `LedgerBreakupDialog` + PDF | `generate_supplier_statement_pdf` | `purchase_master`, `payments`, `purchase_return_master` | Double-counts bill-linked payments; `statements/` leaks across companies | PARTIALLY IMPLEMENTED |
| H. Customer and Supplier | Payment reminders | No | No | No | Not implemented | NOT IMPLEMENTED |

### Module I. GST Management (India) (`ui/sales/*.py`, `ui/inventory/*.py`, `ui/reports/reports.py`, `accounting_tabs.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| I. GST Management | GST configuration | `SettingsView` (`enable_gst` toggle + Shop GSTIN) | Saved in `Setting` | `settings` | `enable_gst='false'` breaks editing existing GST invoices (`sales.py:1402`); no composition/regular scheme toggle | PARTIALLY IMPLEMENTED |
| I. GST Management | GSTIN validation | No | `len(gstin) == 15` check in `build_gst_compliance_data` only | `customers.gst`, `suppliers.gst` | No 15-char GSTIN regex or checksum verification anywhere | NOT IMPLEMENTED |
| I. GST Management | HSN/SAC | Inputs on `ProductDialog` & `BillingDialog`; table in `Reports` | Aggregated in `build_gst_compliance_data` (`hsn_rows`) | `products.hsn_code`, `sales_items.hsn_code`, `service_jobs.sac_code` | Optional everywhere; `ServiceJob` SAC omitted from HSN/SAC reports; `PurchaseReturnItem.hsn_code` unpopulated | PARTIALLY IMPLEMENTED |
| I. GST Management | CGST, SGST and IGST | Full split in `SalesView`; `CGST+SGST` only in `Purchase`, `Quotation`, `Service` | `calculate_gst_line` (`utils/formatters.py`) | `sales_*`, `purchase_*`, `sales_return_*`, `purchase_return_*` | `SalesView` works; `Purchase` hardcodes `CGST+SGST` (`total_igst=0.0`); `Service` ignores IGST & GL | PARTIALLY IMPLEMENTED |
| I. GST Management | Inclusive GST calculation | `SalesView`, `QuotationsView`, `SalesReturn`, `PurchaseView` (`tax_mode_combo`) | `calculate_gst_line(..., tax_mode="inclusive")` | `sales_master.tax_mode`, `purchase_master.tax_mode` | `SalesView` accurate; `PurchaseView` crashes (`KeyError`); `PurchaseReturn` doubles tax on inclusive bills | PARTIALLY IMPLEMENTED |
| I. GST Management | Exclusive GST calculation | `SalesView`, `QuotationsView`, `PurchaseView` | `calculate_gst_line(..., tax_mode="exclusive")` | `tax_mode` column | `SalesView` accurate; `PurchaseView` crashes (`KeyError`) | PARTIALLY IMPLEMENTED |
| I. GST Management | Input Tax Credit | `ReportsView` GST Tab (`GSTR-2`) | `build_gst_compliance_data` | `purchase_*`, `purchase_return_*` | Corrupted by `PurchaseView` bugs, missing IGST ITC, and hardcoded 18% Purchase Return subtraction | PARTIALLY IMPLEMENTED |
| I. GST Management | Sales register | `SalesView` History + `ReportsView` `GSTR-1` table & Excel export | Queries `SalesMaster` | `sales_master` | Exportable; `GSTR-1` UI table doesn't show Credit Note deductions matching summary cards | PARTIALLY IMPLEMENTED |
| I. GST Management | Purchase register | `PurchaseView` History + `ReportsView` `GSTR-2` table & Excel export | Queries `PurchaseMaster` | `purchase_master` | Exportable (`Export Data Reports` & GST Excel) | PARTIALLY IMPLEMENTED |
| I. GST Management | GSTR-1 report | UI table (invoices only) + Excel (`B2B/B2CL/B2CS/CDNR/HSN`) + **Export GSTR-1 JSON** | `build_gst_compliance_data` (`accounting_tabs.py`) | `sales_*`, `sales_return_*` | **JSON invalid vs GSTN `GST3.0.4` schema** (missing `itms`/`rt`, raw UI keys in `b2cl`/`b2cs`/`hsn`/`cdnr`, includes supplier debit notes in `cdnr`, omits GST `ServiceJob`) | PARTIALLY IMPLEMENTED |
| I. GST Management | GSTR-3B report | **Excel sheet only** (`GSTR-3B Summary`); no UI tab | `gstr3b_rows` in `build_gst_compliance_data` | Derived | Inherits Purchase Return `18%` bug and omits GST `ServiceJob` outward tax | PARTIALLY IMPLEMENTED |
| I. GST Management | Credit and debit note reporting | Excel sheet `Credit & Debit Notes` + card netting | `build_gst_compliance_data` (`:209-307`) | `sales_return_*`, `purchase_return_*` | Debit notes hardcoded to 18% slab (`:292`); mixes GSTR-1 CDNR and GSTR-2/3B in JSON | PARTIALLY IMPLEMENTED |
| I. GST Management | E-invoice integration | No | No | No IRN / Ack / QR columns | Not implemented | NOT IMPLEMENTED |
| I. GST Management | E-way bill integration | Button **Export E-Way Bill JSON** (`reports.py`) | `eway_json` (`accounting_tabs.py:365-387`) | `sales_master` dispatch fields | Missing mandatory E-Way Bill fields (`userGstin`, addresses/pincodes, `transMode`, `transDistance`, `vehicleNo`, `itemList`); skips non-GST >= ₹50k bills | PARTIALLY IMPLEMENTED |

### Module J. Banking and Cash Management (`ui/banking/bank_cash_view.py`, `ui/payments/payments.py`, `ui/masters/bank_accounts.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| J. Banking and Cash | Multiple cash accounts | No (single Cash Drawer) | Single `CashTransaction` table + `1001` GL | `cash_transactions` | Cannot define separate Petty Cash / Counter Cash tills | NOT IMPLEMENTED |
| J. Banking and Cash | Multiple bank accounts | `BankAccountsView` + `BankCashView` | CRUD (`bank_accounts.py`, `bank_cash_view.py`) | `bank_accounts` | Supported; opening balances do not post to GL `1002`/`3001` | PARTIALLY IMPLEMENTED |
| J. Banking and Cash | Bank transactions | `BankCashView` + `PaymentsView` | `BankTransaction` inserts | `bank_transactions` | Desyncs from `BankAccount.balance` in Expenses/Salary; collides on `source_type='direct'` in MoneyTransfer | PARTIALLY IMPLEMENTED |
| J. Banking and Cash | Bank reconciliation | No | No | No `reconciled`/`cleared_date` fields | Not implemented | NOT IMPLEMENTED |
| J. Banking and Cash | Cash transfers | `BankCashView` Tab 3 + `PaymentsView` Tab 4 (`FundTransfer`) | Updates `BankAccount.balance` & Cash/Bank tx | `fund_transfers` | `PaymentsView.delete_fund_transfer_record` corrupts source bank & leaves orphan rows; **zero GL Contra vouchers**; no period lock | PARTIALLY IMPLEMENTED |
| J. Banking and Cash | Payment tracking | `PaymentsView` + `BankCashView` | Queries `Payment` / `CashTransaction` / `BankTransaction` | `payments` | Works cleanly for standard bills; crashes on customers with `ServiceJob` (`C4`) | PARTIALLY IMPLEMENTED |
| J. Banking and Cash | Receipt tracking | `PaymentsView` Customer Collections + History + PDF receipt | `save_customer_collection`, `print_payment_receipt` | `payments` | Crashes on `ServiceJob` (`C4`); `ServiceJob` repayments leak `source_type='service'` mismatch | PARTIALLY IMPLEMENTED |
| J. Banking and Cash | Bank statement import | No | No | No | Not implemented | NOT IMPLEMENTED |

### Module K. Financial Reports (`ui/reports/reports.py`, `ui/reports/accounting_tabs.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| K. Financial Reports | Profit and Loss Account | `FinancialStatementsTab` Tab 1 + PDF/Excel | `compute_profit_and_loss` (`accounting.py:384`) | Operational tables (NOT GL) | **Missing COGS/Opening-Closing Inventory**, excludes `DirectTransaction` withdrawals & `MoneyTransfer` fee income, ignores manual `JournalEntry`s | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Balance Sheet | `FinancialStatementsTab` Tab 2 + PDF/Excel | `compute_balance_sheet` (`accounting.py:468`) | Operational tables (NOT GL) | **Ignores `as_of_date`** (except P&L), excludes `ServiceJob` AR/GST, clamps advances, plugs equity (`Assets - Liabilities`) | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Trading Account | Merged as top section of P&L table (`Total Trading Revenue`, `Gross Profit`) | Inside `compute_profit_and_loss` | Same as P&L | Same missing COGS / inventory valuation defect (`Gross Profit = Revenue - Purchases`) | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Trial Balance | `FinancialStatementsTab` Tab 0 + PDF/Excel | `compute_trial_balance` (`accounting.py:327`) | `accounts`, `journal_lines` | Column header mismatch (`Period Dr/Cr` shows Closing totals at `:826`); unbalanced across business due to unposted modules & missing COGS | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Cash Flow Statement | No | No | No | Not implemented | NOT IMPLEMENTED |
| K. Financial Reports | Fund Flow Statement | No | No | No | Not implemented | NOT IMPLEMENTED |
| K. Financial Reports | Day Book | No | No | No | Not implemented | NOT IMPLEMENTED |
| K. Financial Reports | General Ledger | `AccountingTab` (COA + last 250 vouchers + lines) | Queries `JournalEntry` & `JournalLine` | `journal_entries`, `journal_lines` | Missing account-level filtered GL report with running balance; `"Synchronized None"` UI bug | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Cash Book | `ReportsView` Tab 0 (`setup_ledgers_tab`) | Queries `CashTransaction` | `cash_transactions` | Missing date filter & PDF/Excel export directly on Ledger tab | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Bank Book | `ReportsView` Tab 0 (`setup_ledgers_tab`) | Queries `BankTransaction` | `bank_transactions`, `bank_accounts` | Missing date filter; header balance reads `BankAccount.balance` instead of ledger sum | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Outstanding Receivables | `ReportsView` Tab 3 + `AgeingReportTab` | Queries `SalesMaster`, `Customer`; `compute_aging_report` | `customers`, `sales_master` | Excludes `ServiceJob`; double-counts linked payments in customer breakup; Ageing ignores returns & `credit_days` | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Outstanding Payables | `ReportsView` Tab 4 + `AgeingReportTab` | Queries `PurchaseMaster`, `Supplier`; `compute_aging_report` | `suppliers`, `purchase_master` | Double-counts linked payments in supplier breakup; Ageing ignores Purchase Returns | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Sales Register | `ReportsView` Exports Tab + `SalesView` History + GST Tab | `run_excel_export` | `sales_master`, `sales_items` | Works cleanly for operational export | FULLY IMPLEMENTED |
| K. Financial Reports | Purchase Register | `ReportsView` Exports Tab + `PurchaseView` History + GST Tab | `run_excel_export` | `purchase_master`, `purchase_items` | Works cleanly for operational export | FULLY IMPLEMENTED |
| K. Financial Reports | Stock Summary | `ReportsView` Inventory Exports / `ProductsView` / `GodownsView` | Queries `Product`, `GodownStock` | `products`, `godown_stocks` | Split across 3 views; lacks consolidated warehouse-matrix stock summary | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Stock Ledger | No | No | No | Not implemented | NOT IMPLEMENTED |
| K. Financial Reports | Stock Valuation | Balance Sheet (`purchase_price * stock_qty`) + Profitability Tab (FIFO) | `compute_balance_sheet`, `ReportsView` FIFO (`:84`) | `products`, `purchase_items`, `sales_items` | Two conflicting valuation methods; FIFO ignores `ExistingStockItem` & `base_qty` | PARTIALLY IMPLEMENTED |
| K. Financial Reports | Tax Reports | `ReportsView` Tab 5 (`GST Returns GSTR-1/2/3B`) + Excel/JSON | `fetch_gst_data`, `build_gst_compliance_data` | `sales_*`, `purchase_*`, `*return_*` | Slab breakdown works for Sales; corrupted by `PurchaseView` bugs, 18% Purchase Return hardcoding, and invalid GSTN JSON | PARTIALLY IMPLEMENTED |

### Module L. User and Security Management (`ui/login_window.py`, `ui/settings/user_management.py`, `utils/permissions.py`, `database.py`, `licensing/*`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| L. User and Security | User registration | `UserEditDialog` (`user_management.py:76`) | Creates `User` with hashed password & JSON perms | `users` | Admin-only user creation in Settings; password complexity not enforced | PARTIALLY IMPLEMENTED |
| L. User and Security | Login and authentication | `LoginWindow` (`login_window.py`) | `get_hash` lookup (`:378`) + active flag | `users`, `settings` | **CRITICAL**: stores raw plaintext `remembered_password` in `settings` (`:378-380`); unsalted SHA-256 (`database.py:302`) | PARTIALLY IMPLEMENTED |
| L. User and Security | Role-based access control | `UserEditDialog` permission tree | `utils/permissions.py` (`has_permission`, `enforce_ui_permissions`) | `users.role`, `users.permissions` | **UI ONLY**: `has_permission` never called inside backend save/delete methods; only hides buttons/tabs | UI ONLY |
| L. User and Security | Module-level permissions | Tree checkboxes (`MODULE_CATEGORIES`) | `enforce_ui_permissions` (`:75`) | `users.permissions` | **Bypassable**: wrong `MastersView` indices (`2/3/4`), missing `Units`/`Godowns`, `Ctrl+Shift+*`/`Ctrl+Alt+*` shortcuts switch into hidden tabs | PARTIALLY IMPLEMENTED |
| L. User and Security | Action-level permissions | `view`/`add`/`edit`/`delete` checkboxes | `enforce_crud_buttons` on 5 Master tabs only | `users.permissions` | Never enforced on `Sales`, `Purchase`, `Payments`, `Services`, `Expenses`, `Staff`, `Settings`, `Users`, `Company Manager`, `Ctrl+N`, or double-click edit | UI ONLY |
| L. User and Security | User activity logs | `AuditTrailTab` (`accounting_tabs.py`) | `record_audit_log` (`database.py:563`) | `audit_logs` | Skips `LOGIN`, `UserManagement`, `Settings` (password/shop/restore), `CompanyManager`, `BankCash`, `MoneyTransfer`, `ExistingStock`, `Masters` CRUD (`0` rows in `inventory.db`) | PARTIALLY IMPLEMENTED |
| L. User and Security | Audit trail | `AuditTrailTab` + PDF export | Queries `AuditLog` | `audit_logs` | Most entries record `username="system"` instead of logged-in user; search caps at latest 300 rows before filtering (`:1067`) | PARTIALLY IMPLEMENTED |
| L. User and Security | Password management | `SettingsView` Change Password + `ResetPasswordDialog` | `get_hash` (unsalted SHA-256) | `users.password_hash` | Functional UI; weak unsalted SHA-256 hashing; lacks audit logging & complexity policy | PARTIALLY IMPLEMENTED |
| L. User and Security | Session management | `main.py:86-148` loop + `Logout` button | In-memory `user_data` dict | `settings` (`remember_credentials`) | No idle auto-lock/timeout; Login pre-auth selector mutates active company (`companies.json`) before authentication | PARTIALLY IMPLEMENTED |
| L. User and Security | Data access restrictions | None beyond top-level UI tab hiding | None | None | No godown/branch/user-scoped record filtering; any user who opens Dashboard search views all invoices/bills/parties (`dashboard.py:460+`) | NOT IMPLEMENTED |

### Module M. Administration and Configuration (`ui/settings/settings.py`, `ui/company_dialog.py`, `utils/db_backup.py`, `database.py`, `licensing/*`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| M. Admin & Config | Company profile | `SettingsView` Shop Details tab | `save_shop_details` | `settings` (`shop_name`, `shop_gst`, etc.) | Works + updates `companies.json` name; clips horizontally on `1200x750` (`minWidth 820`); skips audit log | PARTIALLY IMPLEMENTED |
| M. Admin & Config | Multiple companies | `CompanyManagerDialog` + Header button + Login dropdown (`F6` toggle) | `create_company`, `switch_company_db`, `delete_company`, `rename_company` | `companies.json` + `companies/*.db` | Separate SQLite DB per company works, **but leaks** `statements/`, `invoices/transfer_*.pdf`, `translations.json`, and `factory_restore` backup dir | PARTIALLY IMPLEMENTED |
| M. Admin & Config | Multiple branches | No (warehouses/godowns only) | No | `godowns` (warehouse table only) | No branch entity, branch GSTIN, or branch P&L/accounting separation | NOT IMPLEMENTED |
| M. Admin & Config | Multiple warehouses | `GodownsView` (`godowns.py`) | `Godown`, `GodownStock`, `GodownTransfer` | `godowns`, `godown_stocks` | Works for Sales/Purchase/ExistingStock, missing in Services/manual PurchaseReturn & transfer history | PARTIALLY IMPLEMENTED |
| M. Admin & Config | Financial year | `SettingsView` DB tab (`fy_start_date`, `fy_end_date`) | `save_accounting_period_settings` | `settings` | Persists dates only; **never read by reports, dashboard, or invoice series**; lock date is functional where wired | PARTIALLY IMPLEMENTED |
| M. Admin & Config | Invoice numbering | Manual/auto field in Sales/PO/Returns/Services/Quotations | `generate_next_*_number` (`database.py:311-529`) | Various doc tables | Prefix not configurable in Settings; `SalesView` uses `INV-{last_id+1001}` (`sales.py:870`); `Purchase` has no auto-numbering | PARTIALLY IMPLEMENTED |
| M. Admin & Config | Invoice templates | `SalesView` `pdf_copies_combo` (`Original`, `Duplicate`, `Both`, `80mm Thermal POS`) | `utils/pdf_generator.py` | `Setting` (`sales_pdf_copies`) | Not configurable in Settings; `'thermal'` selection lost on refresh (`sales.py:920`); no custom template designer | PARTIALLY IMPLEMENTED |
| M. Admin & Config | Tax configuration | `SettingsView` (`enable_gst` checkbox) | Saved to `Setting` | `settings` | Single boolean toggle only; disabling it zeroes GST when editing old GST invoices (`sales.py:1402`) | PARTIALLY IMPLEMENTED |
| M. Admin & Config | Print settings | Inline `pdf_copies_combo` + direct OS `os.startfile()` | `Setting` (`sales_pdf_copies`) | `settings` | No printer selection, paper-size/margin settings, or header/footer terms customization in Settings | PARTIALLY IMPLEMENTED |
| M. Admin & Config | Backup and restore | `SettingsView` Database tab (`backup_db`, `restore_db`) | `utils/db_backup.py` | Company `backups/<id>/` | Backup copies live `.db`; `restore_db` overwrites DB file without closing active SQLAlchemy engine or validating `.db` schema | PARTIALLY IMPLEMENTED |
| M. Admin & Config | Data export and import | Export in `ReportsView`; Import in `ExistingStockView` (CSV/Excel); Language Dict export | `pandas` / `openpyxl` / `xlsxwriter` | `existing_stock_*`, etc. | No Customer/Supplier/Product master Excel import or full company data import/export | PARTIALLY IMPLEMENTED |
| M. Admin & Config | Application settings | `SettingsView` (Shop, Theme, Features, Language, DB, License) | `Setting` key-value store | `settings` | Shop details, dynamic color themes, English/Tamil dictionary & feature flags work; offline license private key exposed in source | PARTIALLY IMPLEMENTED |

### Module N. Advanced Features (`ui/*`, `utils/*`, `main.py`)
| Module | Functionality | Frontend | Backend | Database | Business Logic | Status |
|---|---|---|---|---|---|---|
| N. Advanced Features | Barcode scanner integration | `product_code_input` (`SalesView`, `PurchaseView`, `PO`, `ExistingStock`) | Keyboard-wedge `returnPressed` lookup | `products.product_code` | Mixed with Serial Number text box; no dedicated `barcode` column or instant-add scanner mode; `PO` misses `_skip_enter_nav` | PARTIALLY IMPLEMENTED |
| N. Advanced Features | POS billing | `SalesView` `"80mm Thermal POS"` print option | `generate_thermal_sales_pdf` (`pdf_generator.py`) | `sales_master` | Generates 80mm receipt PDF, **but** no dedicated touch POS UI, split tender, cash drawer kick, or `'thermal'` persistence | PARTIALLY IMPLEMENTED |
| N. Advanced Features | WhatsApp invoice sharing | No | No | No | Not implemented | NOT IMPLEMENTED |
| N. Advanced Features | PDF invoice generation | ReportLab generators (`utils/pdf_generator.py`) | Invoices, Services, Returns, PO, Quotes, Barcodes, Statements | Company `invoices/` + global `statements/` | Sales & PO A4 PDFs are strong; Return PDF crashes (`NameError` in `sales_return.py`); 5 PDF generators fail XML `&`/`<` escaping | PARTIALLY IMPLEMENTED |
| N. Advanced Features | Excel and CSV export | `ReportsView` Exports, GST Excel, Financial Statements Excel, Expenses Excel | `pandas` + `xlsxwriter` | Multi-table queries | Operational & Financial Excel exports work (GST sheets have 18% debit-note & UI mismatch defects) | PARTIALLY IMPLEMENTED |
| N. Advanced Features | Global search | `DashboardView` top search bar (`ui/dashboard.py:410+`) | Queries Invoices, Purchases, Jobs, Customers, Suppliers, Products | Core tables | Works cleanly across 6 entities, **but completely bypasses RBAC** and allows view/edit jump with broken tab indices | PARTIALLY IMPLEMENTED |
| N. Advanced Features | Mobile responsive UI | No (Desktop fixed/min widths e.g. `1200x750`, `minWidth 820`) | N/A | N/A | Designed for desktop (`1200x750+`); clips in `SettingsView` on smaller widths | NOT IMPLEMENTED |
| N. Advanced Features | PWA support | No | No | No | Desktop PySide6 app only (no web frontend/service worker) | NOT IMPLEMENTED |
| N. Advanced Features | API integration | No | No REST/GraphQL/webhook layer | N/A | Desktop direct SQLAlchemy calls only (no HTTP API or E-Invoice/WhatsApp/Bank API) | NOT IMPLEMENTED |
| N. Advanced Features | Automated backup | `SettingsView` checkbox + `main.py:136-145` clean exit hook | `auto_backup_active_company(keep_last=10)` (`db_backup.py:60`) | `settings` (`auto_backup_on_exit`) | Runs cleanly on normal exit, **also fires right after `Factory Restore` wipe**, risking pruning good snapshots | PARTIALLY IMPLEMENTED |
| N. Advanced Features | Multi-currency | No | No | No currency/FX columns | Hardcoded `₹` / `Rs.` INR formatting throughout | NOT IMPLEMENTED |
| N. Advanced Features | Multi-company support | `CompanyManagerDialog`, header button, Login `F6` toggle | `database.py:49-299` (`companies.json` + isolated DBs) | `companies/*.db` | Live switching works for admins, **leaks** `statements/`, `invoices/transfer_*.pdf`, `translations.json`, and `factory_restore` backups | PARTIALLY IMPLEMENTED |
| N. Advanced Features | Approval workflows | No | No | No | No Maker-Checker, discount/credit override PIN, PO/Quotation/Adjustment approval states | NOT IMPLEMENTED |
| N. Advanced Features | Business analytics | Profitability FIFO table (`ReportsView`) | On-the-fly FIFO (`reports.py:84`) | `purchase_items`, `sales_items` | No visual charts, KPI trends, ABC analysis, or slow/dead-stock analytics; FIFO ignores `ExistingStockItem` & `base_qty` | PARTIALLY IMPLEMENTED |

---

## Section 3 – Implemented Functionalities

Based strictly on traced code and verified execution (`test_db.py` + read-only verification probes), the following capabilities are genuinely operational today (noting edge caveats where listed):

1. **Core SQLite Multi-Company Storage & Bootstrapping (`database.py`, `models.py`):** Automatic schema creation (`49` tables), non-destructive SQLite `ALTER TABLE` startup migrations, and runtime switching across `inventory.db` and `companies/*.db`.
2. **Unit & 2-Level Unit Conversion Master (`ui/masters/units.py`, `utils/unit_converter.py`):** Complete CRUD with circular-reference prevention, sub-unit deletion guard, and accurate `calculate_base_qty` conversion in `SalesView`, `PurchaseView`, and `ExistingStockView`.
3. **Expense Categories Master (`ui/expenses/expenses_view.py` Tab 2):** Full CRUD with deletion protection when expenses are linked.
4. **Core Sales Invoice Creation (`ui/sales/sales.py`):** Decimal `ROUND_HALF_UP` inclusive/exclusive GST (`calculate_gst_line`), CGST+SGST & IGST switching, godown stock deduction (`adjust_godown_stock`), customer balance update, `CashTransaction`/`BankTransaction` logging, `post_sale_voucher`, `record_audit_log`, `validate_period_open`, and Tally-style A4 PDF generation (when customer/item names avoid `&`/`<` on thermal receipts and no subsequent edit occurs after linked `Payment` collections).
5. **Cash Drawer & Bank Transfers (`ui/banking/bank_cash_view.py`, `ui/masters/bank_accounts.py`):** Multiple bank accounts CRUD, Bank <-> Cash / Bank <-> Bank `FundTransfer` (create + atomic deletion reversal inside `BankCashView`, though not mirrored in GL or `PaymentsView` delete), and `DirectTransaction` tracking.
6. **Multi-Godown Warehouse Transfers (`ui/masters/godowns.py`, `database.py:460-499`):** Warehouse CRUD, derived Main Shop stock invariant (`Product.stock_qty - sum(GodownStock)`), and `GodownTransferDialog` moving stock cleanly between Main Shop and Godowns.
7. **Staff Directory & Daily Attendance (`ui/staff/staff_view.py`):** Staff CRUD, code auto-generation, daily Present/Absent/Half-Day attendance register, and Cash salary payout slips (`Cash` mode works cleanly; `Bank` mode skips `BankAccount.balance`).
8. **Operational Registers & Excel Exports (`ui/reports/reports.py`):** Working Sales Register & Purchase Register Excel exports, Expense Analytics Excel/PDF (`ui/expenses/expenses_view.py`), Inventory FIFO profitability table (for single-unit purchased items), and categorized Report Directory UI.
9. **Multi-Language (English/Tamil) & Dynamic Theme Engine (`utils/translator.py`, `styles.py`, `ui/settings/settings.py`):** Live stylesheet accent customization (`get_theme_stylesheet`) and bilingual toggle persisted in `settings`.
10. **Code128 Barcode Label PDF Sheet & A4 Quotation/Challan PDF (`utils/pdf_generator.py`):** Generates valid 3x8 A4 Code128 barcode label sheets and Quotation/Financial Statement PDFs (verified on clean alphanumeric data).
11. **Clean-Exit Auto-Backup (`utils/db_backup.py:60`, `main.py:136`):** Automatically copies active company `.db` into `backups/<company_id>/` and retains the last 10 snapshots.

---

## Section 4 – Missing Functionalities

The following modules/features from the target specification do **not** exist in the codebase:

- **Dashboard:** Stock Valuation KPI card, P&L summary card, Monthly/Yearly comparison metrics, and visual Charts/Business Analytics graphs.
- **Masters:** Account Groups hierarchy/CRUD (`Account.parent_name` is unused text), Services inside `Product` master (`is_service` / `sac_code`), PAN number field on Customers/Suppliers/Shop, Product `gst_rate` column, Customer/Supplier/Product bulk Excel import.
- **Inventory:** Batch/Lot management, Expiry date tracking & expiry alerts (only unused `ProductSerial.warranty_expiry` exists), Maximum stock limits (`max_stock_limit`), explicit `reorder_qty`, unified Stock Ledger running-balance report, Weighted Average inventory valuation, persisted FIFO cost layers, and dedicated Barcode field (separate from SKU/Serial).
- **Sales & Fulfilment:** Sales Orders (`SalesOrder` entity), Delivery Challan stock deduction/reservation, Invoice-level Discount on `SalesMaster`, Split-tender payments (Cash + Bank on one invoice), Approval workflows / discount PIN gate, WhatsApp/Email sharing.
- **Purchase:** Purchase Enquiries / RFQs, Goods Received Notes (GRN), Purchase Discounts (line or bill level), Freight & Additional Charges, Supplier price catalog / rate history.
- **Accounting & Treasury:** Cash Flow Statement, Fund Flow Statement, Day Book, Account-wise General Ledger drill-down report, Financial Year Closing entries (transferring P&L to Retained Earnings), Multiple Cash Accounts (Petty Cash tills), Bank Reconciliation (BRS), Bank Statement CSV/Excel import, Recurring Expenses, Payment Reminders.
- **GST (India):** GSTIN format & checksum validation, E-Invoice integration (NIC JSON/IRN/QR), GSTR-2A/2B reconciliation/import, full GSTN schema validation.
- **Security & Admin:** Enforcement of RBAC at backend/controller level, User record-level data access restrictions (godown/branch scoping), Failed login / User-management / Master-CRUD audit logging, Session timeout/idle lock, Password complexity rules, Multi-Branch entities/GSTINs, Configurable invoice prefixes/FY series reset.
- **Platform & Enterprise:** Mobile-responsive layout, Web/PWA support, REST/GraphQL API layer, Multi-currency (`FX`) support.

---

## Section 5 – Incomplete Functionalities

Features that exist in UI and/or database schema but are broken, half-wired, or bypass key business/accounting logic:

1. **Purchase Invoice Entry (`ui/inventory/purchase.py`):** UI exists with Exclusive/Inclusive tax toggle and Auto Round Off, **but crashes on `Add Item` (`KeyError` at `:1078-1079`) and swaps `(total, round_off)` (`:1266`)**, lacks IGST support, and skips godown stock checks on edit/delete.
2. **Sales Return & Credit Notes (`ui/sales/sales_return.py`):** Form, GST-inclusive extraction, and GL posting exist, **but PDF generation crashes post-commit (`NameError: generate_sales_return_pdf`)**, `delete_return` crashes (`NameError: sn_val`), no cumulative return cap exists, manual adds omit GST/units/serials, `QSpinBox` crashes on float qty, and `SalesMaster.balance_receivable` is never reduced.
3. **Purchase Return & Debit Notes (`ui/inventory/purchase_return.py`):** Form, stock reversal, and GL posting exist, **but `view_details` crashes (`NameError: p_code`)**, `PurchaseReturnItem` stores zero GST/HSN/serials, GSTR-2 hardcodes 18% slab, inclusive invoices double-count tax, and `PurchaseMaster.balance_payable` is never reduced.
4. **Customer Collections on Service Jobs (`ui/payments/payments.py`):** Dropdown tries to load Service Jobs, **crashes (`AttributeError: advance_amount`)**, and `BillingDialog` (`ui/services/jobs.py`) never debits `Customer.outstanding_balance` or posts `ServiceJob` revenue/GST to GL (`4002`/`2100`).
5. **Double-Entry Financial Statements (`utils/accounting.py`, `ui/reports/accounting_tabs.py`):** COA, Journal Entries, Trial Balance, P&L, Balance Sheet, and Ageing tabs exist, **but P&L, BS, and Ageing bypass the GL**, P&L lacks COGS/Inventory adjustment, BS ignores `as_of_date`, Trial Balance headers mismatch Closing vs Period columns, and 6 transaction modules skip GL completely.
6. **GSTR-1 JSON, GSTR-3B & E-Way Bill JSON (`ui/reports/accounting_tabs.py`):** Export buttons produce JSON/Excel files, **but GSTR-1 JSON violates GSTN `GST3.0.4` schemas** (`b2cl`, `b2cs`, `cdnr`, `hsn`, `b2b.inv.itms`), mixes supplier debit notes into GSTR-1 `cdnr`, omits GST `ServiceJob`s, and E-Way JSON omits required address/item/vehicle fields.
7. **Purchase Orders & PO-to-Bill Conversion (`ui/inventory/purchase_order.py`, `purchase.py:2017`):** Category filter crashes (`category_id`), low-stock loader crashes on float `stock_qty`, and `load_from_po` skips `calculate_base_qty` and reads nonexistent `Product.gst_rate`.
8. **Quotations / Proforma / Delivery Challan (`ui/sales/quotations.py`):** Ignores IGST, drops invoice discounts on DB save/print/convert, breaks `base_qty` on unit-converted `convert_to_sale`, sets `"Converted"` prematurely, and leaves `converted_sales_id` empty.
9. **Customer Credit Control (`customers.py`, `sales.py:1627`):** `credit_limit` displays an unprotected Yes/No prompt (no PIN/admin check/audit log), while `credit_days` is completely unused.
10. **Role-Based Access Control (`utils/permissions.py`):** Permission matrix is persisted per user, **but shifted on `MastersView` tabs, ignored on `Units`/`Godowns`/all action buttons outside 5 Master tabs, and bypassed by keyboard shortcuts & Dashboard search**.
11. **Godown Transfers & Opening Stock (`godowns.py`, `existing_stock.py`):** Transfers lack a history/print/revert view, period lock, audit log, and serial godown updates; Existing Stock posts zero GL entries and bypasses period lock.
12. **Customer & Supplier Party Ledgers (`reports.py:1674-1855`, `ledger_dialog.py`):** Double-count bill-linked payments and mask discrepancies behind synthetic `"OPENING"` rows.

---

## Section 6 – Critical Accounting Issues

1. **Split-Brain Accounting (`utils/accounting.py` vs `ui/reports/`):**
   - `compute_trial_balance` aggregates `journal_lines`, whereas `compute_profit_and_loss`, `compute_balance_sheet`, and `compute_aging_report` query operational tables directly. Therefore, **manual Journal/Contra vouchers (`ManualJournalDialog`) never affect Profit & Loss or Balance Sheet**, and P&L / BS numbers diverge from the Trial Balance.
2. **Missing Cost of Goods Sold (COGS) & Conflicting Purchase Treatment (`utils/accounting.py:124-190, 445`):**
   - `post_sale_voucher` records revenue (`4001`) and GST (`2100`), **but never credits `1200 Inventory Asset` or debits COGS**.
   - `post_purchase_voucher` debits `5001 Purchase / Cost of Goods` (an Expense account), **not `1200 Inventory Asset`**, whereas `post_stock_adjustment_voucher` debits/credits `1200 Inventory Asset`.
   - Similarly, `compute_profit_and_loss` (`line 445`) calculates `gross_profit = total_revenue - net_purchases` with **zero Opening Stock or Closing Stock adjustment** — falsely booking all unsold inventory purchased in the period as a 100% loss.
3. **Six Modules Bypass the General Ledger Completely:**
   - `ServiceJob` revenue (`4002 Service & Repair Income`) & Service Output GST (`2100`) are never posted (`inventory.db`: 17 `ServiceJob` rows, `0` `service` journal entries). Yet `BillingDialog.handle_billing_save` calls `post_payment_voucher` (`credit 1100 Accounts Receivable`), pushing `1100` negative in Trial Balance. `JobCardDialog` advances and `BillingDialog.record_payment_immediate` installments also skip GL (`sync_missing_journal_vouchers` explicitly skips `job_id`).
   - `FundTransfer` (Cash <-> Bank), `DirectTransaction` (Capital injections, direct income/withdrawals), `MoneyTransfer` (`service_charge` fee income + remittance clearing), `ExistingStockMaster` (Opening stock), and `BankAccountDialog` (Bank opening balance) **never post any `JournalEntry`**.
4. **Bank Account Balance Desync Across Expenses, Staff Payroll & Payments:**
   - `ExpenseDialog.save_expense` (`ui/expenses/expenses_view.py:258, 291`) and `ExpensesView.delete_expense` (`:562`) insert/delete `BankTransaction` rows **without modifying `BankAccount.balance`**.
   - `SalaryPaymentDialog.save_payout` (`ui/staff/staff_view.py:463`) and `StaffView.delete_salary_record` (`:1065`) insert/delete `BankTransaction` rows **without modifying `BankAccount.balance`**. `StaffView.delete_staff` (`:729`) bulk-deletes staff without reverting bank balances or deleting cash/bank/journal entries.
   - `PaymentsView.delete_fund_transfer_record` (`ui/payments/payments.py:1275-1319`) deducts from destination bank without crediting source bank and leaves `CashTransaction`/`BankTransaction` records orphaned.
5. **Double-Counting of Installment Payments on Invoice/Bill Edits & Ledger Breakups:**
   - Editing any `SalesMaster` (`sales.py:1674, 1874, 2413`) or `PurchaseMaster` (`purchase.py:1382, 1531, 1838`) that received follow-up collections/payments in `PaymentsView` deletes only `source_type='sale'`/`'purchase'` cash/bank rows, then records the full `paid_amount` again — double-counting every installment in Cash/Bank and GL.
   - Deleting a `SalesMaster` or `PurchaseMaster` (`sales.py:2329`, `purchase.py:1951`) deletes child `Payment` rows without deleting their `JournalEntry(ref_type='payment')` vouchers.
   - `load_customer_breakup` / `load_supplier_breakup` (`reports.py:1674-1855`) and `LedgerBreakupDialog` (`ledger_dialog.py`) double-credit linked payments (`s.paid_amount` + `Payment.amount`), hiding discrepancies as fake `"OPENING"` balances.
6. **Balance Sheet Structural Errors (`utils/accounting.py:468-507`):**
   - `as_of_date` is ignored for Cash, Bank, Receivables, Payables, Inventory Valuation, and GST; `Account.opening_balance` is ignored; `ServiceJob` AR and Output GST are omitted; `max(0.0, ...)` hides Customer/Supplier Advances; `owner_equity_and_reserves` is computed as a plug (`total_assets - total_liabilities`).
7. **Unchecked Negative Cash Balance & Collision on `source_type='direct'`:**
   - `MoneyTransfer` logs Cash/Bank transactions under `source_type='direct'` (`money_transfer.py:461`), colliding with `DirectTransaction` during `delete_transfer` (`:625`).
   - Verified in `inventory.db`: `cash_bal = -217,975.0` because `Purchase`, `Expenses`, `Payments`, and `SalesReturn` do not check available Cash Drawer funds.
8. **Tax Accounting Misstatements:**
   - **Purchase Entry** swaps `(total, round_off)` (`purchase.py:1266`) and crashes on `KeyError` (`:1078`).
   - **Customer/Supplier Returns** do not reduce `SalesMaster.balance_receivable` or `PurchaseMaster.balance_payable`, skewing Ageing and pending-bill selectors.

---

## Section 7 – Inventory Issues

1. **Negative Stock Clamp Masking Real Variances & Bypassing `@validates` (`database.py:496`, `stock_adjustment.py:303`):**
   - `Product.@validates('stock_qty')` (`models.py:77`) and `GodownStock.@validates('stock_qty')` (`models.py:131`) forbid `< 0`, yet `adjust_godown_stock` (`database.py:496`) and `StockAdjustmentView.save_adjustment` (`stock_adjustment.py:303`) pre-clamp `max(0.0, ...)`. This allows stock and GL (`post_stock_adjustment_voucher`) to diverge whenever insufficient stock is adjusted.
2. **Godown Desyncs Across Purchases, Services & Transfers:**
   - `PurchaseView` edit/delete only checks global `prod.stock_qty`, not `get_location_stock(session, purchase.godown_id, prod_id)` (`purchase.py:1355, 1910`).
   - `ServiceJob` spare parts (`jobs.py:1933`) ignore `GodownStock` and `calculate_base_qty` entirely, deducting only from `Product.stock_qty` and breaking `get_shop_stock`.
   - `ExistingStockView.revert_history_entry` skips godown-level availability checks.
   - `GodownTransferDialog` moves `GodownStock` without updating `ProductSerial.godown_id`.
3. **Sub-Unit Conversion Broken in 3 Entry Flows:**
   - **PO -> Purchase Conversion** (`purchase.py:2038`): `load_from_po` sets `base_qty = qty` instead of `calculate_base_qty`.
   - **Quotation -> Sale Conversion** (`sales.py:2561`): `load_from_quotation` hardcodes `base_qty = qty`.
   - **Manual Sales Returns** (`sales_return.py:617`) and **Manual Purchase Returns** (`purchase_return.py:553`): lack unit selectors or use `QSpinBox` (`sales_return.py:233`), breaking fractional/bulk returns.
4. **Delivery Challan Does Not Track Physical Dispatch (`quotations.py`):**
   - Creating a `"Delivery Challan"` inside `QuotationsView` leaves `Product.stock_qty` and `GodownStock` untouched, causing inventory discrepancies when challans are issued ahead of billing.
5. **Dual Conflicting Valuation Models:**
   - `compute_balance_sheet` (`accounting.py:478`) multiplies `Product.stock_qty * Product.purchase_price` (latest cost overwrite), while `ReportsView` FIFO (`reports.py:84`) ignores `ExistingStockItem` opening lots and matches on `qty` instead of `base_qty`.
6. **Sales Return Quantity Over-Return & Serial Bugs:**
   - `SalesReturnEntryWidget.on_invoice_selected` (`:444`) sets `max_qty = item.qty` without subtracting already-returned qty across earlier credit notes.
   - `ProductSerial` matching queries only `serial_no` (not `(product_id, serial_no)`) on Sales (`:1835`), Purchase (`:1502`), and Sales Return (`:898`), and `SalesView` never blocks re-selling `"Sold"`/`"Defective"` serials.

---

## Section 8 – GST Compliance Gaps

1. **Purchase Entry Broken (`ui/inventory/purchase.py`):** `_recalc_line_fields` KeyError (`:1078`), tuple swap (`:1266`), and **no IGST support** (all purchases force `CGST+SGST`, `total_igst=0.0`).
2. **Purchase Return / Debit Note Misreporting (`ui/inventory/purchase_return.py`, `ui/reports/accounting_tabs.py:292`):**
   - `PurchaseReturnItem` stores `0.0` for `gst_rate`, `cgst_amount`, `sgst_amount`, `igst_amount`, `tax_amount`, `taxable_value`, and `hsn_code`.
   - `build_gst_compliance_data` (`accounting_tabs.py:292-296`) subtracts every Debit Note from the **`18.0%` slab** regardless of actual item tax slabs.
   - Loading an inclusive Purchase Bill into Purchase Return adds tax on top of inclusive rates (`:429-431`).
3. **Service Job GST Excluded from GST Compliance (`ui/reports/accounting_tabs.py`):**
   - `ServiceJob` supports `gst_enabled`, `gst_rate`, `sac_code`, `taxable_amount`, `total_gst`, yet `build_gst_compliance_data` never queries `ServiceJob`, omitting all service tax liability and SAC totals from GSTR-1, GSTR-3B, HSN/SAC Summary, and JSON exports (plus `BillingDialog.fill_full_balance` / `record_payment_immediate` omit Service GST).
4. **GSTR-1 JSON Non-Compliant with GSTN `GST3.0.4` Specification (`accounting_tabs.py:338-363`):**
   - `b2b` lacks mandatory `itms` / `itm_det` rate array (`rt`).
   - `b2cl`, `b2cs`, `cdnr`, and `hsn` emit human-readable UI column headers (`"Invoice No"`, `"Taxable Value"`, `"HSN"`) instead of GSTN JSON fields (`rt`, `txval`, `iamt`, `camt`, `samt`, `sply_ty`, `hsn_sc`, `ntty`).
   - `cdnr` wrongly injects `PurchaseReturnMaster` (Supplier Debit Notes) and unregistered customer returns into GSTR-1 `cdnr`.
5. **E-Way Bill JSON Incomplete (`accounting_tabs.py:365-387`) & No E-Invoice:**
   - Missing mandatory NIC E-Way fields (`userGstin`, seller/buyer addresses & pincodes, `transMode`, `transDistance`, `vehicleNo`, `itemList`) and skips non-GST >= ₹50k invoices. Zero E-Invoice (IRN/QR) support.
6. **GSTR-1 / GSTR-2 UI Tables vs Card Totals Mismatch (`reports.py:2176-2467`):**
   - `gstr1_table` and `gstr2_table` list gross invoices without displaying Credit/Debit note rows while header KPI cards show net-of-notes values. B2B/B2CL/B2CS/HSN/GSTR-3B have no UI sub-tabs (Excel export only).
7. **Zero GSTIN Regex/Checksum Validation & Missing State Codes:**
   - `Customer`, `Supplier`, and `Shop` GSTINs are unvalidated (`len == 15` only in reports). `INDIAN_STATE_CODES` (`utils/formatters.py:184-198`) lacks `"28"`, `"97"`, and `"99"`. Turning off global `enable_gst` corrupts edits to old GST invoices (`sales.py:1402`).

---

## Section 9 – Database Architecture Review

Verified live on `d:\mobileshop\inventory.db` (`mode=ro`) and `models.py` / `database.py`:

1. **Complete Table Inventory (49 Tables in `inventory.db`):**
   - **Core & Auth (4):** `users`, `settings`, `audit_logs`, `accounts`
   - **Masters (8):** `customers`, `suppliers`, `products`, `categories`, `brands`, `models`, `units`, `godowns`
   - **Inventory & Warehouse (7):** `godown_stocks`, `godown_transfers`, `godown_transfer_items`, `existing_stock_master`, `existing_stock_items`, `stock_adjustments`, `stock_adjustment_items`, `product_serials` *(8 inventory tables)*
   - **Sales & Quotes (6):** `quotation_master`, `quotation_items`, `sales_master`, `sales_items`, `sales_return_master`, `sales_return_items`
   - **Purchase (6):** `purchase_order_master`, `purchase_order_items`, `purchase_master`, `purchase_items`, `purchase_return_master`, `purchase_return_items`
   - **Service Center (3):** `service_jobs`, `service_job_status_history`, `service_parts`
   - **Finance & Accounting (9):** `bank_accounts`, `bank_transactions`, `cash_transactions`, `payments`, `fund_transfers`, `direct_transactions`, `money_transfers`, `journal_entries`, `journal_lines`
   - **Expenses & Payroll (5):** `expense_categories`, `expenses`, `staff`, `staff_attendance`, `staff_salary_payments`
2. **Referential Integrity & Foreign Key Deficits:**
   - **`PRAGMA foreign_keys = 0`** across all SQLAlchemy connections (`database.py:136, 155`). Because cascade constraints are ORM-only and Master delete dialogs (`ProductsView`, `CustomersView`, `SuppliersView`, `StaffView`) do not check historical references, deleting a Customer, Supplier, Product, or Staff member leaves orphaned FK references (`sales_master.customer_id`, `sales_items.product_id`, `expenses`, `bank_transactions`, etc.).
   - **Polymorphic Unconstrained IDs:** `Payment.party_id`, `CashTransaction.source_id`, `BankTransaction.source_id`, `JournalEntry.ref_id`, `AuditLog.user_id` lack DB-level constraints and allow type/ID collisions (e.g., `MoneyTransfer` colliding with `DirectTransaction` on `source_type='direct'`).
3. **Missing Indexes (`INDEX_COUNT: 33` including SQLite unique autoindexes):**
   - Only 5 explicit non-unique indexes exist (`po_number`, `journal_entries.date/entry_number/ref_type/ref_id`, `audit_logs.timestamp`, `product_serials.serial_no`, `quotation_master.doc_number`).
   - High-cardinality FKs and filter columns (`sales_master.date`, `sales_master.customer_id`, `purchase_master.date`, `purchase_master.supplier_id`, `sales_items.sales_id/product_id`, `purchase_items.purchase_id/product_id`, `payments.party_id/sales_id/purchase_id`, `cash_transactions.date`, `bank_transactions.date`, `journal_lines.entry_id/account_id`) lack explicit indexes, degrading report queries at scale.
4. **Unused Tables & Columns:**
   - `ProductSerial.warranty_expiry` (`models.py:1006`) — never read/written.
   - `Account.parent_name` (`models.py:943`) — no group hierarchy.
   - `Customer.credit_days` (`models.py:40`) — captured in UI, never evaluated.
   - `QuotationMaster.converted_sales_id` (`models.py:1071`) — always `NULL`.
   - `ServiceJobStatusHistory` (`models.py:373`) — inserted, never displayed.
   - `Product.imei` (`models.py:68`) — retained for legacy/tests, unused in UI forms (`ProductDialog`).
   - `PurchaseReturnItem` GST/HSN/serial columns (`gst_rate`, `cgst_amount`, `sgst_amount`, `igst_amount`, `tax_amount`, `taxable_value`, `hsn_code`, `serial_no`) — present in schema (`models.py:701-709`) but never populated in UI (`purchase_return.py:854`).
5. **Missing Audit & Concurrency Controls:**
   - Many operational tables (`customers`, `suppliers`, `products`, `sales_master`, `purchase_master`, `payments`, `expenses`) lack `created_at`, `updated_at`, `created_by`, `updated_by` columns.
   - Multi-company DB files share global `statements/`, `invoices/transfer_*.pdf`, `translations.json`, and `factory_restore` backup paths (`companies/backups/` vs `backups/<id>/`), risking cross-company file mixing.

---

## Section 10 – Security and Permissions Review

1. **CRITICAL — Plaintext Credential Persistence (`ui/login_window.py:310-380`):**
   - Verified in live `inventory.db` and `companies/sun_ro_system_20261214_123533.db`: `('remembered_password', 'admin')` is written as raw plaintext into `settings`. Any copy/backup `.db` leaks login passwords in cleartext.
2. **CRITICAL — Unsalted SHA-256 & Predictable Default Admin (`database.py:302, 907, 230`):**
   - `get_hash` computes raw unsalted SHA-256 without salt or PBKDF2/Argon2/bcrypt work factor. Default `admin`/`admin` is seeded on new DBs and factory reset without forced first-login password rotation.
3. **CRITICAL — Client-Side Private Key & Hardcoded Vendor Credentials (`licensing/crypto_utils.py:18-22`, `manager.py:316`, `ui_activation.py:36-46, 89-101`):**
   - `DEFAULT_PRIVATE_KEY` (Ed25519 signing key) and vendor portal password hashes + plaintext passwords in source comments ship in the desktop bundle, enabling offline self-signing/license tampering (`Ctrl+Shift+V` on dialogs opens Vendor Portal).
4. **CRITICAL — UI-Only RBAC with Index Bugs & Multiple Bypasses (`utils/permissions.py`, `ui/main_window.py`, `ui/dashboard.py`):**
   - `has_permission()` is **never called outside `utils/permissions.py`** — zero backend/handler enforcement.
   - **Shifted Tab Mapping (`utils/permissions.py:133-138`):** Maps `MastersView` tab `2` (`Brands`) -> `"customers"`, `3` (`Customers`) -> `"suppliers"`, `4` (`Suppliers`) -> `"products"`, leaving `5` (`Units`) and `6` (`Godowns`) always visible.
   - **Shortcut & Drill-Down Bypasses:** `Ctrl+Shift+P..G`, `Ctrl+Alt+1..8`, `Ctrl+N` (`main_window.py:360-387, 566-588`), Dashboard Global Search (`dashboard.py:460+`), and double-clicking rows (`user_management.py:406`, `bank_cash_view.py:1188`) open restricted dialogs/tabs even when buttons are disabled.
   - **Unprotected Screens:** `Sales`, `Purchase`, `Quotations`, `StockAdjustment`, `Services`, `Payments`, `Expenses`, `Staff`, `Settings` (`edit`), `UserManagement` (`add/edit/delete/reset`), `CompanyManager` (`add/delete/switch/toggle`), and `ExistingStock` lack CRUD action checks.
5. **HIGH — Incomplete Audit Trail Coverage (`database.py:563`, `inventory.db`):**
   - Live `audit_logs` row count = **`0`** in both `inventory.db` and `sun_ro_system_20261214_123533.db`.
   - Login/logout, user management, password changes, restores, shop settings changes, company creation/deletion, bank transfers, direct transactions, money transfers, opening stock, and all master CRUD actions emit **no audit log**, and logged transactions default `username` to `"system"`.
6. **MEDIUM — Pre-Auth Company Mutation & Restore Risks (`ui/login_window.py:210`, `utils/db_backup.py:29`):**
   - Switching the login company dropdown calls `switch_company_db(comp_id)` before login (`companies.json` rewritten unauthenticated). `restore_db` overwrites the active `.db` without validating SQLite integrity or closing active DB connections, and `factory_restore_data` triggers `auto_backup_active_company` on `main_window.close()`.

---

## Section 11 – UI/UX Review

1. **Desktop Layout & Responsiveness:**
   - `MainWindow` sets `setMinimumSize(1200, 750)` (`ui/main_window.py:28`) and opens maximized (`main.py:97`). Fixed/minimum card widths such as `SettingsView` Shop Details (`card.setMinimumWidth(820)` at `settings.py:274` with `ScrollBarAlwaysOff` at `:263`) and Change Password (`form_frame.setMinimumWidth(800)` at `:564`) clip horizontally at 1200px or higher DPI scaling.
   - **No Mobile Responsiveness / PWA:** Pure desktop PySide6 layouts.
2. **Navigation & Dashboard Bugs:**
   - Newly redesigned `ReportsView` (`ui/reports/reports.py`) uses a grouped left directory rail + stacked workspace + KPI cards (eliminating clipped horizontal tabs and mnemonic `&` bugs).
   - **Broken Dashboard Jump Links:** `DashboardView.view_customer_details` (`dashboard.py:594`) jumps to Masters tab `2` (`Brands`) instead of `3` (`Customers`), and `view_supplier_details` (`:712`) jumps to `3` (`Customers`) instead of `4` (`Suppliers`).
   - Double-clicking Onsite jobs (`🏠 000001`) in `ServicesView` (`jobs.py:2267, 2410`) fails lookup due to emoji prefix in the table cell text.
3. **Design System Inconsistencies:**
   - Dark-themed cards (`#1a0b0b`, `#1b1b32`) inside `SettingsView` DB/Maintenance tabs (`settings.py:736, 1402`) and licensing dialogs clash with the light porcelain (`#f6f8fa`) enterprise theme.
   - `DashboardView` (`:314`) sets `Qt.yellow` text on white cells (low contrast).
   - `AccountingTab` Trial Balance shows `"Period Dr"`/`"Period Cr"` headers for Closing totals (`accounting_tabs.py:826`), and `sync_vouchers` prints `"Synchronized None..."` (`:652`).
   - `AuditTrailTab` filters only the newest 300 rows rather than querying DB (`:1067`).
4. **Form Usability, Loading & Error Handling:**
   - `Purchases` and `Sales` use smooth search combos and inline `+` quick-add buttons, plus Indian formatting; however, `SalesView` calls `session.commit()` *before* PDF generation (`sales.py:1913`), leaving `editing_sales_id` unreset if PDF fails (e.g., locked open file), and `SalesReturnEntryWidget` leaves stale items in the table after post-commit `NameError`.
   - `ServicesView.view_job_details` (`jobs.py:2622`) displays pre-tax line items alongside GST-inclusive totals without showing the tax breakdown.
5. **Print Layouts (`utils/pdf_generator.py`):**
   - A4 Tally `generate_sales_pdf` escapes XML via `_esc()`, **but** `generate_thermal_sales_pdf`, `generate_service_pdf`, `generate_sales_return_pdf`, `generate_quotation_pdf`, and `generate_barcode_labels_pdf` pass raw text to ReportLab `Paragraph(...)` — causing crashes whenever customer/product/complaint strings contain `&` or `<`.

---

## Section 12 – Testing Results

### Executed Checks & Tests (Run Read-Only During Audit)
1. **`C:/Users/sun/AppData/Local/Programs/Python/Python315/python.exe -m unittest test_db.py`:**
   - **Result:** **`Ran 15 tests in 4.406s — OK`** (`15/15 passed`, `0 failures`, `0 errors`).
   - **Coverage Gap Revealed:** Inspection of `test_db.py:1-956` shows all 15 tests execute direct SQLAlchemy ORM row inserts/updates against `inventory.db`. They **do not** invoke any UI save/edit/delete controllers (`PurchaseView`, `SalesView`, `SalesReturn`, `PurchaseReturn`, `PaymentsView`, `BillingDialog`, `ExpensesView`, `StaffView`), GST math, Period Lock, RBAC, or GL journal posting.
2. **Non-Destructive Runtime & Schema Inspection Probe (`inventory.db` `mode=ro` + `utils/*` + `models.py`):**
   - Confirmed `TABLE_COUNT: 49`, `INDEX_COUNT: 33`, `PRAGMA foreign_keys = 0`.
   - Confirmed `service_jobs = 17` rows vs `journal_entries (ref_type='service') = 0` rows vs `journal_entries (ref_type='payment') = 16` rows, `audit_logs = 0` rows.
   - Confirmed `calculate_gst_line` returns keys `['cgst_amount', 'gross_amount', 'igst_amount', 'rate_excl', 'rate_incl', 'sgst_amount', 'tax_amount', 'taxable_value', 'total']` (`purchase.py:1078-1079` fails `KeyError`).
   - Confirmed `round_invoice_total(1180.40, apply_round_off=True)` returns `(-0.4, 1180.0)` (`purchase.py:1266` swaps `total` & `round_off`).
   - Confirmed `ServiceJob.advance_amount` = `False`, `ServiceJob.advance_payment` = `True`, `Product.gst_rate` = `False`, `Product.category_id` = `False`, and `sync_missing_journal_vouchers` has no `return` statement.
3. **Inspection of `scratch/test_godown_system.py`:**
   - Verified via `read_file` that it mutates live `inventory.db` via `init_db()` and test inserts/transfers; **NOT executed** to obey the strict read-only audit constraint.

### Unverified / Untested Areas
- Interactive live PySide6 UI click-through tests for every dialog and button (beyond static code path trace and prior `test_db.py` / offscreen import checks) were not executed in order to keep all databases untouched.
- Live E-Way Bill / GSTR-1 portal upload acceptance on the official GSTN Offline Tool (verified schema incompatibility via direct key comparison against `accounting_tabs.py:117-387`).
- Multi-user concurrent write locking in SQLite across simultaneous company instances.

---

## Section 13 – Critical Bugs and Risks

### CRITICAL
1. **`PurchaseView` crashes on Add Item (`KeyError: 'taxable_amount'`) & swaps `(total, round_off)`** — `ui/inventory/purchase.py:1078-1079, 1266`. Completely breaks Purchase Invoice GST line/total calculation and saving.
2. **`SalesReturn` crashes post-commit (`NameError: generate_sales_return_pdf`) & crashes on delete (`NameError: sn_val`)** — `ui/sales/sales_return.py:1-13, 1009, 1311, 1368`. Every return print/save/delete fails.
3. **`PaymentsView` crashes on customers with Repair Service Jobs (`AttributeError: ServiceJob.advance_amount`)** — `ui/payments/payments.py:2230-2235, 2417-2445`.
4. **Service Billing omits GL Revenue (`4002`) & GST (`2100`) and corrupts `Customer.outstanding_balance`** — `ui/services/jobs.py:1768, 1929, 1999, 3070`, `ui/payments/payments.py:2958`, `utils/accounting.py:283`.
5. **Editing Sales Invoice or Purchase Bill with follow-up `Payment` records double-counts Cash, Bank Balance & GL Receipts/Payments** — `ui/sales/sales.py:1674, 1874, 2413`, `ui/inventory/purchase.py:1382, 1531, 1838`.
6. **`ExpensesView` & `StaffView` fail to deduct/restore `BankAccount.balance` on Bank payouts, edits & deletes** — `ui/expenses/expenses_view.py:258, 291, 562`, `ui/staff/staff_view.py:463, 729, 1065`.
7. **`PaymentsView.delete_fund_transfer_record` deducts destination bank without crediting source bank or deleting Cash/Bank ledger entries** — `ui/payments/payments.py:1275-1319`.
8. **Plaintext Passwords (`remembered_password`) stored in DB (`settings`) + Unsalted SHA-256 + Client-Side Signing Private Key & Hardcoded Vendor Passwords** — `ui/login_window.py:378-380`, `database.py:302`, `licensing/crypto_utils.py:18`, `licensing/ui_activation.py:36-46`.

### HIGH
9. **Split-Brain Accounting (`compute_profit_and_loss` / `compute_balance_sheet` ignore GL `JournalLine`s, P&L lacks COGS/Inventory adjustment, BS ignores `as_of_date`)** — `utils/accounting.py:384-507`.
10. **Six Transaction Flows Skip General Ledger** (`ServiceJob`, `FundTransfer`, `DirectTransaction`, `MoneyTransfer`, `ExistingStockMaster`, `BankAccount` opening balance) + orphan `Payment` JVs left on Sale/Purchase/Job delete.
11. **`MoneyTransfer` collides with `DirectTransaction` on `source_type='direct'`, wiping unrelated direct ledger rows on delete, and logs Cash In even on `"Pay Later"`** — `ui/money_transfer.py:446, 461, 625`.
12. **`PurchaseOrderDialog` crashes on Category filter (`InvalidRequestError: category_id`) and fractional stock (`QSpinBox`)** — `ui/inventory/purchase_order.py:548, 789`.
13. **`PurchaseReturnHistoryWidget.view_details` crashes (`NameError: p_code`); Debit Notes drop per-item GST, double-count inclusive tax, and GSTR-2 hardcodes `18%` slab** — `ui/inventory/purchase_return.py:429, 854, 1191`, `ui/reports/accounting_tabs.py:292`.
14. **GSTR-1 JSON invalid against GSTN `GST3.0.4` schema & omits `ServiceJob` GST; E-Way Bill JSON missing mandatory transport/address/item fields** — `ui/reports/accounting_tabs.py:117-387`.
15. **Purchase Entry has zero IGST support (`CGST+SGST` hardcoded)** — `ui/inventory/purchase.py:1299`.
16. **RBAC is UI-only, `MastersView` tab permissions are shifted off-by-one (`Brands`/`Customers`/`Suppliers`/`Units`/`Godowns`), and bypassed by shortcuts + Dashboard Search** — `utils/permissions.py:133-138`, `ui/main_window.py:360-387`, `ui/dashboard.py:460+`.
17. **SQLite `PRAGMA foreign_keys = 0` & Missing Child Checks on Master Delete allow orphaned Sales/Purchase rows** — `database.py:136`, `ui/masters/*.py`.
18. **Party Ledgers double-count invoice-linked payments (`s.paid_amount` + `Payment.amount`), and Returns do not reduce `balance_receivable`/`balance_payable`** — `ui/reports/reports.py:1674-1855`, `ui/sales/sales_return.py:922`, `ui/inventory/purchase_return.py:886`.
19. **Stock & Godown Integrity Gaps:** Negative clamps (`max(0.0, ...)`) bypass `@validates`; Service parts skip `GodownStock`; Purchase edit/delete skip godown balance check; PO/Quotation conversion breaks `base_qty`; Sales Returns lack cumulative return cap & `QSpinBox` breaks float quantities.

### MEDIUM
20. **ReportLab XML Unescaped `&`/`<` crashes 5 PDF generators** (`generate_thermal_sales_pdf`, `generate_service_pdf`, `generate_sales_return_pdf`, `generate_quotation_pdf`, `generate_barcode_labels_pdf`).
21. **Audit Trail logs `0` events for Login, Users, Settings, Companies, Bank/Cash, Existing Stock, and Masters**; logs `"system"` instead of logged-in user; search limits to newest 300 rows first.
22. **Multi-Company File Leaks:** `statements/`, `invoices/transfer_*.pdf`, `translations.json`, and `factory_restore` backups leak outside `companies/<id>/`; `factory_restore` + `restore_db` hazard with exit auto-backup.
23. **`SalesView` thermal POS copy setting drops on refresh (`sales.py:920`); `enable_gst=false` strips GST on editing old GST bills (`sales.py:1402`).**
24. **Dashboard broken Masters jump links (`view_customer_details` -> Brands, `view_supplier_details` -> Customers) & Onsite job emoji double-click failure (`jobs.py:2267`).**
25. **Missing Missing/Null Bank guards (`sales.py`, `sales_return.py`, `payments.py`), `sync_missing_journal_vouchers` returns `None` (`accounting_tabs.py:652`), `Period Lock` bypassed in `BankCashView`/`MoneyTransfer`/`ExistingStock`, Trial Balance column header mismatch (`accounting_tabs.py:826`), and duplicate/conflicting Category delete fallback (`'General'` vs `'Phones'`).**

### LOW
26. **`SettingsView` horizontal clipping (`minWidth 820` on 1200px screen) & dark-card / `Qt.yellow` contrast glitches.**
27. **`QuotationMaster.discount` absent from DB schema (`quotations.py` prints/converts `0.0`); `doc_no_input` static prefix; `INDIAN_STATE_CODES` missing `28`/`97`/`99`.**
28. **Unused columns/tables (`ProductSerial.warranty_expiry`, `Customer.credit_days` enforcement, `Account.parent_name`, `QuotationMaster.converted_sales_id`, `ServiceJobStatusHistory` UI).**

---

## Section 14 – Recommended Development Roadmap

### Phase 1: Critical Fixes (Immediate Stabilization — Blocking Crashes & Data Corruption)
1. Fix `purchase.py`: use `calc["taxable_value"]` and `calc["tax_amount"]` (`:1078-1079`), unpack `round_off, total = round_invoice_total(...)` (`:1266`), and add `gst_type` (`CGST+SGST` / `IGST`) selector.
2. Fix `sales_return.py` & `purchase_return.py`: import `generate_sales_return_pdf`, replace undefined `sn_val` (`:1368` -> `item.serial_no` + set `"Sold"` on return delete) & `p_code` (`purchase_return.py:1191`), switch `QSpinBox` to `QDoubleSpinBox`, cap returnable quantity cumulatively per invoice, populate `PurchaseReturnItem` GST/HSN fields, and reduce `SalesMaster.balance_receivable` / `PurchaseMaster.balance_payable` on return.
3. Fix `payments.py` & `jobs.py`: change `advance_amount` to `advance_payment` (or `total_amount`/`paid_amount`), fix `BillingDialog` & `PaymentsView` `Customer.outstanding_balance` accounting for `ServiceJob`, align service `Payment` `Cash`/`BankTransaction` `source_type='payment'`, include Service GST in `fill_full_balance` / `record_payment_immediate`, and fix `JobCardDialog` `cust_id` + contractor duplicate guard.
4. Fix Bank Balance & Double-Counting bugs: update `BankAccount.balance` atomically in `ExpensesView` & `StaffView`; fix `PaymentsView.delete_fund_transfer_record`; separate `MoneyTransfer` `source_type='money_transfer'` from `'direct'` and skip cash-in on `'Pending'`; prevent `Sales`/`Purchase` edit from re-posting linked `Payment` rows and delete `payment` JVs on invoice/bill/job delete.
5. Security Emergency Fixes: remove plaintext `remembered_password` storage (use OS keyring/DPAPI or stop storing password), switch `get_hash` to salted `hashlib.scrypt`/`PBKDF2-HMAC` + upgrade on login, remove `DEFAULT_PRIVATE_KEY` & vendor passwords from client code, and escape XML (`_esc`) across all PDF generators.

### Phase 2: Essential Missing Modules & Permission Hardening
1. Enforce RBAC in backend/action handlers (`has_permission`) across all Save/Edit/Delete/Export/Print actions, fix shifted `MastersView` tab indices (`0..6`), and gate keyboard shortcuts + Dashboard search drill-downs.
2. Expand `record_audit_log` to Login/Logout, User Management, Settings, Company Manager, Bank/Cash, Existing Stock, and Masters CRUD, passing active `user_data['username']` and removing the 300-row pre-filter cap.
3. Build **Day Book**, **Cash Flow Statement**, **Account-wise General Ledger Drill-Down**, and **Dedicated Stock Ledger** (chronological inward/outward running balance).
4. Add **Customer/Supplier Advance Adjustment** workflow, `Customer.credit_days` overdue warnings/ageing calculation, and GSTIN regex + checksum validation.

### Phase 3: Accounting and Inventory Improvements
1. Unify Financial Statements onto the General Ledger (`JournalEntry`/`JournalLine`) or reconcile 100%: post `COGS` (`Dr 5002 COGS / Cr 1200 Inventory Asset`) on Sales/Returns, book Purchases to `1200 Inventory Asset`, implement `post_service_voucher` (`4002`/`2100`), and post `FundTransfer`, `DirectTransaction`, `MoneyTransfer`, `ExistingStockMaster`, and `BankAccount` opening balances.
2. Upgrade `compute_profit_and_loss` (true Opening + Purchases - Closing Inventory COGS) and `compute_balance_sheet` (strict historical `as_of_date` balances + equity rollups without forced plugs).
3. Fix PO category filter (`Product.category` string), fractional stock `QSpinBox`, `load_from_po` / `load_from_quotation` `calculate_base_qty`, Godown transfer history/revert UI + `ProductSerial.godown_id` moves, Service parts godown deduction, and remove `max(0.0, ...)` negative stock clamps that mask GL discrepancies.
4. Fix Party Ledger breakup double-counting (`s.paid_amount` vs `Payment.amount`), enable SQLite `PRAGMA foreign_keys = ON`, and add DB indexes on dates and foreign keys.

### Phase 4: GST and Statutory Reporting
1. Fix `build_gst_compliance_data` to use per-item `PurchaseReturnItem` GST slabs (eliminating `18%` hardcoding), include GST-enabled `ServiceJob` outward tax & SAC totals, and separate Customer Credit Notes vs Supplier Debit Notes.
2. Align `GSTR-1 JSON` strictly to GSTN `GST3.0.4` payload formats (`b2b.inv.itms`, `b2cl`, `b2cs`, `cdnr`/`cdnur`, `hsn.data`) and populate full NIC **E-Way Bill JSON** fields (`userGstin`, pincodes, `itemList`, transport details).
3. Add UI sub-tabs for **GSTR-3B**, **B2B/B2CL/B2CS**, **CDNR**, and **HSN/SAC Summary**, plus **GSTR-2A/2B Reconciliation** & **E-Invoice (NIC IRN/QR)** integration if needed for B2B turnover thresholds.

### Phase 5: Advanced Features, Multi-Company Hygiene & Optimization
1. Complete **Multi-Company isolation** for `statements/`, `invoices/transfer_*.pdf`, `factory_restore` backups, and `restore_db` connection disposal + factory-restore/auto-backup conflict.
2. Add **Sales Orders**, **Purchase Discounts & Freight**, **Bank Reconciliation (BRS)** & statement import, **Batch/Expiry Management**, **Recurring Expenses**, **WhatsApp/Email PDF sharing**, **Financial Year Closing wizard**, and Dashboard P&L / Stock Valuation / Analytics charts.
3. Build a real automated **Controller & Integration Test Suite** covering UI workflows -> DB -> GL Trial Balance invariants -> PDF/GST outputs (extending beyond `test_db.py`'s direct ORM tests).

---

## Section 15 – Overall Assessment

Metrics below are counted **strictly row-by-row from Section 2** across all 14 audited modules (evaluating complete end-to-end Frontend -> Backend -> Database -> Business Logic -> Accounting/GST integrity):

- **Total modules audited:** **14** (Modules A through N)
- **Total functionalities checked:** **180**
  - Module counts: A (`9`) + B (`12`) + C (`16`) + D (`17`) + E (`12`) + F (`19`) + G (`8`) + H (`11`) + I (`14`) + J (`8`) + K (`18`) + L (`10`) + M (`12`) + N (`14`) = `180`
- **Status breakdown (`5 + 137 + 36 + 2 + 0 = 180`):**
  - **Fully implemented (`FULLY IMPLEMENTED`):** **5** (`2.8%`) — `Units of measurement`, `Cash sales`, `Expense categories`, `Sales Register`, `Purchase Register`
  - **Partially implemented (`PARTIALLY IMPLEMENTED`):** **137** (`76.1%`)
  - **Missing (`NOT IMPLEMENTED`):** **36** (`20.0%`)
  - **UI Only (`UI ONLY`):** **2** (`1.1%`) — `Role-based access control`, `Action-level permissions`
  - **Backend Only (`BACKEND ONLY`):** **0** (`0.0%`)
  - **Unverified (`NEEDS VERIFICATION`):** **0** (`0.0%` at static inspection level; see Section 12 for live GUI click-through & GSTN portal upload exclusions)
- **Failed / runtime-crashing functionalities (verified subset of `PARTIALLY IMPLEMENTED`):** **8** (`Purchase invoices`, `Sales returns`, `Credit notes`, `Purchase orders`, `Purchase returns`, `Debit notes`, `Part payments`, `Receipt tracking`) — verified via code trace & schema/signature probes to raise `KeyError`, `NameError`, `AttributeError`, or `InvalidRequestError` in core user actions.
- **Overall completion percentage (based on verified functionality only):**
  - **Strict Production-Ready Completion (`FULLY IMPLEMENTED / 180`):** **`2.8%`** (`5 / 180`)
  - **Defect-Adjusted Functional Coverage:** **`39.2%`** — calculated strictly from verified Section 2 statuses (`(5 × 1.0 + 129 × 0.5 + 8 × 0.1 + 2 × 0.15) / 180 = 70.6 / 180`), reflecting extensive UI/DB scaffolding whose end-to-end reliability is currently held back by Phase 1 runtime crashes, split-brain GL accounting, invalid GSTN JSON payloads, and UI-only RBAC.

