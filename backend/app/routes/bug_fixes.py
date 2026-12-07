"""Bug fix registry — stored in ApplicationSetting and exposed via the
``/bug-fixes`` routes. Pre-seeded with BUG-001 through BUG-035 (all approved).

Admin-only confirmation endpoint: POST /bug-fixes/{id}/confirm.
"""
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Body
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.shared import _get_setting, _ist_wall, _require_admin, _set_setting, _current_user

router = APIRouter(prefix="/bug-fixes", tags=["bug-fixes"])

_REGISTRY_KEY = "bug_fixes.registry"

# Pre-seeded bugs — all approved, committed on the combine-bugfixes branch.
_PRESEEDED: list[dict[str, Any]] = [
    {
        "id": "BUG-001",
        "title": "Frontend PUT /payments/{id} returns 404",
        "description": "Reverted frontend path to /customer-payments/{payment_id}",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "619941b",
        "files_touched": ["frontend/pages/challans.html"],
        "severity": "high",
    },
    {
        "id": "BUG-002",
        "title": "delete_payment not reversing challan balance",
        "description": "Restored balance reversal logic (paid_amount/outstanding_amount)",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "619941b",
        "files_touched": ["backend/app/routes/sales.py"],
        "severity": "high",
    },
    {
        "id": "BUG-003",
        "title": "restore_customer_payment route missing",
        "description": "Restored POST /customer-payments/{id}/restore route",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "619941b",
        "files_touched": ["backend/app/routes/sales.py"],
        "severity": "high",
    },
    {
        "id": "BUG-004",
        "title": "_change_reason 400 on DELETE archive",
        "description": "Frontend sends ?reason= query param; backend reads it",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "619941b",
        "files_touched": ["backend/app/core/shared.py", "frontend/pages/challans.html"],
        "severity": "medium",
    },
    {
        "id": "BUG-005",
        "title": "create_customer_payment crashes on float amount",
        "description": "D(str(amount or 0)) coercion avoids Decimal-float TypeError",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "619941b",
        "files_touched": ["backend/app/routes/sales.py"],
        "severity": "high",
    },
    {
        "id": "BUG-006",
        "title": "update_challan_status bogus boolean columns",
        "description": "Uses dispatched_at/delivered_at instead of non-existent booleans",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "619941b",
        "files_touched": ["backend/app/routes/sales.py"],
        "severity": "high",
    },
    {
        "id": "BUG-007",
        "title": "create_purchase_invoice uses response schema",
        "description": "Uses PurchaseInvoiceCreate input schema instead of PurchaseInvoiceSchema",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "619941b",
        "files_touched": ["backend/app/routes/purchase.py"],
        "severity": "high",
    },
    {
        "id": "BUG-008",
        "title": "create_purchase_invoice it.get() on Pydantic objects",
        "description": "isinstance(it, dict) guard before .get()",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "619941b",
        "files_touched": ["backend/app/routes/purchase.py"],
        "severity": "high",
    },
    {
        "id": "BUG-009",
        "title": "Customer create/update/delete 500",
        "description": "gst_no=customer.gst_no (not .gstin), all 14 fields saved, customer_id auto-generated",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "d324c49",
        "files_touched": ["backend/app/routes/customers.py"],
        "severity": "high",
    },
    {
        "id": "BUG-010",
        "title": "Supplier create/update 500",
        "description": "gst_no=supplier.gst_no, all 14 SupplierCreate fields, supplier_id auto-generated",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "286d9f7",
        "files_touched": ["backend/app/routes/suppliers.py", "backend/app/routes/sales.py"],
        "severity": "high",
    },
    {
        "id": "BUG-011",
        "title": "Product delete not removing from list",
        "description": "delete sets is_active=False so list_products filters it out",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "7f9f2b3",
        "files_touched": ["backend/app/routes/sales.py"],
        "severity": "medium",
    },
    {
        "id": "BUG-012",
        "title": "Employee delete not removing from list",
        "description": "Added is_archived/archived_at/archived_by columns; delete sets is_active=False",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "cf8d19d",
        "files_touched": [
            "backend/app/models/employee.py",
            "backend/app/core/database.py",
            "backend/app/routes/employees.py",
        ],
        "severity": "high",
    },
    {
        "id": "BUG-013",
        "title": "Employee create/update 500 - gstin/gst_no mismatch",
        "description": "gst_no=employee.gst_no, all 14 EmployeeCreate fields saved, employee_id auto-generated",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "7e4590b",
        "files_touched": ["backend/app/routes/employees.py"],
        "severity": "high",
    },
    {
        "id": "BUG-014",
        "title": "Purchase Invoice: manual invoice number ignored and outstanding blank",
        "description": "Backend always auto-generates invoice number, ignoring manual entry. Outstanding amount doesn't reflect paid_amount on HTTP path.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-014",
        "files_touched": ["backend/app/routes/purchase.py", "backend/app/schemas/__init__.py"],
        "severity": "high",
    },
    {
        "id": "BUG-015",
        "title": "Purchase Invoice: Show Archive not working",
        "description": "Backend list_purchase_invoices ignores include_archived query param, always excludes archived invoices.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-015",
        "files_touched": ["backend/app/routes/purchase.py"],
        "severity": "medium",
    },
    {
        "id": "BUG-016",
        "title": "Purchase Invoice: line-item amount not computed from qty/rate/gst",
        "description": "Schema path uses item.amount (default 0) instead of computing qty*rate*(1+gst/100), so Total/Outstanding show 0.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-016",
        "files_touched": ["backend/app/routes/purchase.py"],
        "severity": "high",
    },
    {
        "id": "BUG-017",
        "title": "Purchase Invoice: not auto-confirmed, so raw-material stock never posts",
        "description": "is_confirmed defaults False; _post_purchase_movement returns early, so inventory and movement ledger are never updated.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-017",
        "files_touched": ["backend/app/routes/purchase.py"],
        "severity": "high",
    },
    {
        "id": "BUG-018",
        "title": "Supplier Payment: create rejects input without id, wrong field name",
        "description": "create_supplier_payment uses SupplierPaymentSchema (requires id) instead of SupplierPaymentCreate; accesses payment.reference but schema/model use transaction_ref.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-018",
        "files_touched": ["backend/app/routes/purchase.py"],
        "severity": "high",
    },
    {
        "id": "BUG-019",
        "title": "Supplier Payment: does not reduce invoice outstanding balance",
        "description": "create_supplier_payment creates the payment row but never updates the purchase invoice's paid_amount / outstanding_amount / payment_status, so the balance never decreases.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-019",
        "files_touched": ["backend/app/routes/purchase.py"],
        "severity": "high",
    },
    {
        "id": "BUG-020",
        "title": "Supplier Payment: archive/restore does not revert/re-apply invoice balance",
        "description": "Archive a payment leaves paid_amount/outstanding_amount unchanged on the invoice; restore does not re-add them either. Invoice balance never reflects archived/restored payments.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-020",
        "files_touched": ["backend/app/routes/purchase.py"],
        "severity": "high",
    },
    {
        "id": "BUG-021",
        "title": "Purchase Invoice payment archive/restore: frontend doesn't send reason",
        "description": "deleteInvoicePayment and restoreInvoicePayment don't prompt for or send ?reason=, so _change_reason raises HTTP 400 on money endpoints.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-021",
        "files_touched": ["frontend/pages/invoices.html"],
        "severity": "medium",
    },
    {
        "id": "BUG-022",
        "title": "Purchase Invoice: no confirmation before auto-generating invoice number",
        "description": "Saving with a blank invoice number auto-generates one without confirming with the operator.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-022",
        "files_touched": ["frontend/pages/invoices.html"],
        "severity": "low",
    },
    {
        "id": "BUG-023",
        "title": "Purchase Invoice: transport/other charges not creating expense entries",
        "description": "Transport charges and other charges on a purchase invoice were stored on the invoice but never created as Expense entries, so they never appeared in the expense list.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-023",
        "files_touched": ["backend/app/routes/purchase.py"],
        "severity": "medium",
    },
    {
        "id": "BUG-024",
        "title": "Expense list category shows [object Object]",
        "description": "list_expenses returns category_name as the ExpenseCategory ORM object instead of its name string, so the frontend renders '[object Object]' in the Category column.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-024",
        "files_touched": ["backend/app/routes/reports.py"],
        "severity": "medium",
    },
    {
        "id": "BUG-025",
        "title": "Purchase Invoice: duplicate invoice number returns raw 500 error",
        "description": "Creating a purchase invoice with a duplicate invoice number raised an uncaught IntegrityError (500) with garbage JSON instead of a clear HTTP 409 error.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-025",
        "files_touched": ["backend/app/routes/purchase.py"],
        "severity": "medium",
    },
    {
        "id": "BUG-026",
        "title": "Duplicate unique field returns raw 500 error (raw material, employee, etc.)",
        "description": "Creating records with duplicate unique fields (material_id, employee_id, category name, challan number) raised uncaught IntegrityError (500) with garbage JSON instead of a clear HTTP 409 error. Added pre-checks for raw material material_id, employee employee_id, expense category name, and challan challan_number.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-026",
        "files_touched": [
            "backend/app/routes/raw_materials.py",
            "backend/app/routes/employees.py",
            "backend/app/routes/reports.py",
            "backend/app/routes/sales.py"
        ],
        "severity": "medium",
    },
    {
        "id": "BUG-027",
        "title": "Employee ID not editable - auto-generated only",
        "description": "Employee ID was auto-generated (EMP-XXXX) with no way for operators to manually set or edit it. Added employee_id input field to the create/edit form with duplicate check.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-027",
        "files_touched": [
            "backend/app/routes/employees.py",
            "frontend/pages/employees.html"
        ],
        "severity": "low",
    },
    {
        "id": "BUG-028",
        "title": "Production page: auto-populate product from raw material + packaging fixes",
        "description": "Production page did not auto-populate the Product field when a raw material was selected; material qty defaulted to 0 instead of blank; Packaging stage incorrectly appeared in the entry form (Part 1); savePack raised ReferenceError (sizes out of scope); stale pack sizes caused 'Unknown packaging size' error; wrapper weight not shown in Production Details; FY date filter auto-applied on load hiding old entries. Added related_product_id FK to RawMaterial, material row onchange auto-pick, blank qty default, packaging stage filtered from entry form, hoisted sizes to IIFE scope, refresh product list in pack dialog, wrapper_weight_kg in entry dict, removed FY auto-apply from restoreProductionFilters.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-028",
        "files_touched": [
            "backend/app/models/raw_material.py",
            "backend/app/core/database.py",
            "backend/app/schemas/__init__.py",
            "backend/app/routes/raw_materials.py",
            "backend/app/routes/dashboard.py",
            "backend/app/routes/production.py",
            "frontend/pages/production.html",
            "frontend/pages/raw-materials.html"
        ],
        "severity": "medium",
    },
    {
        "id": "BUG-029",
        "title": "Monthly Product Sales table column widths sized to data content",
        "description": "Monthly Product Sales pivot table columns were forced wide by long product-name header text (white-space: nowrap on th) even though data cells contain short numbers. Changed .analysis-table to table-layout: auto so columns size to cell content, and thead th to white-space: normal so long product names wrap instead of forcing column width. Numeric td cells keep white-space: nowrap for clean right-aligned numbers.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-029",
        "files_touched": [
            "frontend/pages/monthly-sales.html"
        ],
        "severity": "low",
    },
    {
        "id": "BUG-030",
        "title": "Profit & Loss revenue excludes non-confirmed challan statuses",
        "description": "profit_loss() filtered revenue to challans with status == 'confirmed' only, but the database stores statuses in UPPERCASE ('CONFIRMED', 'DELIVERED', 'DISPATCHED', 'PAID', 'PARTIALLY_PAID') so the case-sensitive comparison matched nothing or only the CONFIRMED subset (₹ 9,330). Changed to status != 'draft' so all completed challans (confirmed, paid, delivered, dispatched, partially paid) are included in revenue.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-030",
        "files_touched": [
            "backend/app/routes/reports.py"
        ],
        "severity": "high",
    },
    {
        "id": "BUG-031",
        "title": "Dues Follow-up WhatsApp message in Hindi and English",
        "description": "The WhatsApp reminder message in the Dues Follow-up page was English-only. Changed to a bilingual message (Hindi first, then English) so operators can send reminders in both languages to customers.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-031",
        "files_touched": [
            "frontend/pages/followup.html"
        ],
        "severity": "low",
    },
    {
        "id": "BUG-032",
        "title": "Production History page - missing date/product/status + bad wastage colors",
        "description": "Production History table showed '--' in Date, Product and Status columns because production_history() did not return date, product_name or status per row. Also columns 9-10 (wastage) had blue background/white text that clashed with the existing red wastage coloring. Backend now returns production_date, product name and status per row; frontend removed the blue/white column styling so wastage keeps its red negative styling only.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-032",
        "files_touched": [
            "backend/app/routes/reports.py",
            "frontend/pages/production-history.html"
        ],
        "severity": "medium",
    },
    {
        "id": "BUG-033",
        "title": "Payroll page broken - preview endpoint missing + run_payroll rejects body",
        "description": "The Payroll page crashed with \"Cannot read properties of undefined (reading 'length')\" because GET /payroll/preview did not exist (frontend called it) and POST /payroll/run rejected period from the body (only query param accepted). Added GET /payroll/preview returning {period, lines, totals}; POST /payroll/run now reads period from both query parameter and body; run_payroll validates period and creates SalaryPayment records with uniqueness guard.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-033",
        "files_touched": [
            "backend/app/routes/employees.py",
            "frontend/pages/payroll.html"
        ],
        "severity": "high",
    },
    {
        "id": "BUG-034",
        "title": "Payroll advances/deductions/leaves - wrong field names + missing days calculation",
        "description": "Frontend sent wrong field names to /advances (advance_amount/given_date instead of employee_id/date/amount) and /deductions (amount/deduction_type/period_month instead of employee_id/date/amount). Backend record_leave() didn't set days field (nullable=False) causing 500 error. Fixed frontend to send correct field names and URLs; backend record_leave() now calculates days from start_date/end_date.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-034",
        "files_touched": [
            "backend/app/routes/employees.py",
            "frontend/pages/payroll.html"
        ],
        "severity": "high",
    },
    {
        "id": "BUG-035",
        "title": "Payroll advances/deductions - wrong column name + wrong frontend URLs",
        "description": "Backend record_advance() set date= on EmployeeAdvance model which has given_date column (not date), causing 500 error. Frontend called GET /employees/{id}/advances and /employees/{id}/deductions but backend only has /advances and /deductions (no per-employee paths). Fixed record_advance() to use given_date=; fixed frontend to call /advances?employee_id= and /deductions?employee_id=.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-035",
        "files_touched": [
            "backend/app/routes/employees.py",
            "frontend/pages/payroll.html"
        ],
        "severity": "high",
    },
    {
        "id": "BUG-036",
        "title": "Employees page blank - JS parse error + enum case mismatch 500",
        "description": "Frontend employees-page.js had missing closing brace for openNewEmployeeForm() causing 'Unexpected token )' parse error. Backend GET /employees returned 500 because SQLAlchemy SQLEnum stores/retrieves by enum name (FULL_TIME, ACTIVE) but DB had lowercase values (full_time, active). Fixes: added missing brace; convert string employee_type/status to enums in create/update/import paths; uppercased DB values in both databases.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "4b1cf8d",
        "files_touched": ["frontend/js/employees-page.js", "backend/app/routes/employees.py", "backend/app/services/excel_import.py", "frontend/pages/employees.html"],
        "severity": "high",
    },
    {
        "id": "BUG-037",
        "title": "Missing registry entry - needs investigation",
        "description": "BUG-037 is referenced in the Bug Fix Registry sequence but has no corresponding git commit or documented fix. Needs investigation to identify and record the actual fix.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": None,
        "files_touched": [],
        "severity": "medium",
    },
    {
        "id": "BUG-038",
        "title": "Payroll page frontend - advances API returns array not object",
        "description": "loadEmployeePayroll() expected adv.advances (object wrapper) but the /advances API returns a plain array. Changed adv.advances.length to adv.length, adv.advances.map() to adv.map(), and adv.total_outstanding to a computed sum from the array. Also fixed test code: expect(reg_rows.count()) accepts a Locator, not an int.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "60b167d",
        "files_touched": ["frontend/pages/employees.html", "frontend/pages/payroll.html", "frontend/tests/e2e/test_payroll_flow.py"],
        "severity": "high",
    },
    {
        "id": "BUG-039",
        "title": "Payroll preview - remove duplicate route with is_archived bug",
        "description": "Removed duplicate route in payroll preview that incorrectly filtered by is_archived.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "b1815a7",
        "files_touched": ["backend/app/routes/employees.py"],
        "severity": "medium",
    },
    {
        "id": "BUG-040",
        "title": "Payroll preview - EmployeeAdvance uses advance_amount not amount",
        "description": "EmployeeAdvance uses advance_amount field, not amount. Fixed payroll preview to read the correct field name.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "94dcb9d",
        "files_touched": ["backend/app/routes/employees.py", "backend/tests/test_money_units.py"],
        "severity": "high",
    },
    {
        "id": "BUG-041",
        "title": "Payroll deduction - read deduction_type from payload",
        "description": "Payroll deduction endpoint now reads deduction_type from the request payload instead of using a hardcoded value.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "891c5bc",
        "files_touched": ["backend/app/routes/employees.py"],
        "severity": "medium",
    },
    {
        "id": "BUG-042",
        "title": "Production archive - match both reference_type values / add unit to raw material stock movement",
        "description": "Production archive now matches both reference_type values and adds unit information to raw material stock movements.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "684af8c",
        "files_touched": ["backend/app/routes/production.py"],
        "severity": "high",
    },
    {
        "id": "BUG-043",
        "title": "Production archive reverses stock + dashboard uses production_date",
        "description": "Production archive now reverses stock movements and dashboard uses production_date instead of created_at for consistency.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "4f0d019",
        "files_touched": ["backend/app/routes/dashboard.py", "backend/app/routes/production.py"],
        "severity": "high",
    },
    {
        "id": "BUG-044",
        "title": "Production list - honor include_archived query param",
        "description": "Production list endpoint now honors the include_archived query parameter instead of always excluding archived records.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "1061e3c",
        "files_touched": ["backend/app/routes/production.py"],
        "severity": "medium",
    },
    {
        "id": "BUG-045",
        "title": "Dashboard cash flow KPI shows wrong data",
        "description": "CustomerPayment.payment_date, Expense.date stored as bare date objects (.date()) in DateTime(timezone=True) columns, causing SQLite date-string comparison to fail against datetime month_start on the 1st of the month. Dashboard also compared Expense.date against month_start.date() (date) instead of month_start (datetime). Fixed by storing full datetimes and using consistent month_start (datetime) comparison in all three cash-flow queries.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "APPROVED: BUG-045",
        "files_touched": [
            "backend/app/routes/sales.py",
            "backend/app/routes/purchase.py",
            "backend/app/routes/reports.py",
            "backend/app/routes/dashboard.py"
        ],
        "severity": "high",
    },
    {
        "id": "BUG-046",
        "title": "Add floating scroll-to-top / scroll-to-bottom buttons on data tables",
        "description": "Added floating ▲/▼ scroll buttons on the right edge of every page with a tall data table (challans, invoices, production, expenses, payroll, inventory, raw materials, suppliers, customers, audit, alerts, etc.). Buttons are injected via window.UI.renderTable() so all existing tables get them automatically. Shows on scroll, dims/disables at top/bottom edge, smooth scroll on click. Dark mode supported, respects prefers-reduced-motion.",
        "status": "approved",
        "approved_at": None,
        "approved_by": None,
        "commit": "93fd9c3",
        "files_touched": ["frontend/js/components.js", "frontend/css/style.css"],
        "severity": "low",
    },
]


def _load_registry(db: Session) -> list[dict[str, Any]]:
    import json

    raw = _get_setting(db, _REGISTRY_KEY)
    if not raw:
        return [dict(b) for b in _PRESEEDED]
    try:
        data = json.loads(raw)
        return data.get("bugs", [])
    except (ValueError, KeyError):
        return [dict(b) for b in _PRESEEDED]


def _save_registry(db: Session, bugs: list[dict[str, Any]]) -> None:
    import json

    _set_setting(db, _REGISTRY_KEY, json.dumps({"version": 1, "bugs": bugs}), category="bug-fixes")


def _next_bug_id(bugs: list[dict[str, Any]]) -> str:
    existing = {int(b["id"][4:]) for b in bugs if b["id"].startswith("BUG-")}
    n = max(existing) + 1 if existing else 1
    return f"BUG-{n:03d}"


@router.get("")
def list_bug_fixes(db: Session = Depends(get_db)):
    bugs = _load_registry(db)
    return {"bugs": bugs}


@router.post("/{bug_id}/confirm")
def confirm_bug_fix(bug_id: str, request, db: Session = Depends(get_db)):
    _require_admin(request, db)
    bugs = _load_registry(db)
    for b in bugs:
        if b["id"] == bug_id:
            if b["status"] == "approved":
                raise HTTPException(status_code=409, detail="Bug fix already approved")
            b["status"] = "approved"
            b["approved_at"] = _ist_wall().isoformat()
            user = _current_user(db, request)
            b["approved_by"] = user.username if user else None
            _save_registry(db, bugs)
            db.commit()
            return {
                "bug_id": bug_id,
                "title": b["title"],
                "status": b["status"],
                "approved_by": b["approved_by"],
                "approved_at": b["approved_at"],
                "confirmed": True,
            }
    raise HTTPException(status_code=404, detail="Bug fix not found")


@router.post("")
def create_bug_fix(data: dict = Body(...), request: Request = None, db: Session = Depends(get_db)):
    _require_admin(request, db)
    title = (data or {}).get("title", "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="Title is required")
    bugs = _load_registry(db)
    bug_id = _next_bug_id(bugs)
    entry = {
        "id": bug_id,
        "title": title,
        "description": (data or {}).get("description", ""),
        "status": "pending",
        "approved_at": None,
        "approved_by": None,
        "commit": (data or {}).get("commit", ""),
        "files_touched": (data or {}).get("files_touched", []),
        "severity": (data or {}).get("severity", "medium"),
    }
    bugs.append(entry)
    _save_registry(db, bugs)
    db.commit()
    return entry
