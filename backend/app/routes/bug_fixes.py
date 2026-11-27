"""Bug fix registry — confirmation + lock for approved fixes.

Endpoints:
  GET    /bug-fixes              list every known bug fix + approval status
  POST   /bug-fixes/{id}/confirm admin confirms (approves) a bug fix

The registry is stored as a single ApplicationSetting (bug_fixes_registry) so
it persists in the deployed app's data/ and survives rebuilds. It is seeded
from docs/bug_fixes_registry.json when the setting is empty.

An approved fix is locked at the code level by .githooks/pre-commit: committing
a change to a file covered by an APPROVED fix requires the commit message to
contain "APPROVED: BUG-###".
"""

import json
from fastapi import APIRouter, Depends, HTTPException, Request

from backend.app.core.database import get_db
from backend.app.core.shared import (
    _audit,
    _get_setting,
    _require_admin,
    _request_user_and_role,
    _set_setting,
    _ist_wall,
)

router = APIRouter()
_REGISTRY_KEY = "bug_fixes_registry"
_SEED_FILE = "docs/bug_fixes_registry.json"

# Embedded seed data so the registry works in the frozen exe, where
# docs/ is NOT bundled by PyInstaller (only frontend/ and VERSION are).
# This mirrors docs/bug_fixes_registry.json; keep both in sync.
_SEED_DATA = {
    "version": 1,
    "bugs": [
        {
            "id": "BUG-001",
            "title": "Frontend PUT /payments/{id} returns 404",
            "description": "savePayment called /payments/{id} but the backend route is /customer-payments/{payment_id}. Reverted to the correct path.",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "619941b",
            "files_touched": ["frontend/pages/challans.html"],
            "severity": "critical"
        },
        {
            "id": "BUG-002",
            "title": "delete_payment no longer reverses challan balance",
            "description": "Archiving a customer payment did not reverse paid_amount/outstanding_amount, inflating paid and deflating outstanding. Restored balance reversal mirroring update_payment delta logic.",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "619941b",
            "files_touched": ["backend/app/routes/sales.py"],
            "severity": "critical"
        },
        {
            "id": "BUG-003",
            "title": "restore_customer_payment route missing",
            "description": "No way to un-archive a customer payment. Restored POST /customer-payments/{id}/restore route.",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "619941b",
            "files_touched": ["backend/app/routes/sales.py"],
            "severity": "critical"
        },
        {
            "id": "BUG-004",
            "title": "_change_reason 400 on DELETE archive",
            "description": "Frontend dropped ?reason= query param on payment archive, causing HTTP 400. _change_reason reads ?reason= and frontend sends it again.",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "619941b",
            "files_touched": ["backend/app/core/shared.py", "frontend/pages/challans.html"],
            "severity": "critical"
        },
        {
            "id": "BUG-005",
            "title": "create_customer_payment crashes on float amount",
            "description": "HTTP layer passes amount as JSON float; raw float caused Decimal - float TypeError. Fixed with D(str(amount or 0)).",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "619941b",
            "files_touched": ["backend/app/routes/sales.py"],
            "severity": "critical"
        },
        {
            "id": "BUG-006",
            "title": "update_challan_status sets non-existent boolean columns",
            "description": "Wrote dispatched/delivered booleans that don't exist on the model (only dispatched_at/delivered_at datetimes). Removed bogus lines.",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "619941b",
            "files_touched": ["backend/app/routes/sales.py"],
            "severity": "critical"
        },
        {
            "id": "BUG-007",
            "title": "create_purchase_invoice uses response schema as input",
            "description": "Used PurchaseInvoiceSchema (requires server fields) instead of PurchaseInvoiceCreate, causing HTTP 422.",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "619941b",
            "files_touched": ["backend/app/routes/purchase.py"],
            "severity": "critical"
        },
        {
            "id": "BUG-008",
            "title": "create_purchase_invoice it.get() on Pydantic objects",
            "description": "Called it.get() on schema objects in HTTP path causing AttributeError. Guarded with isinstance(it, dict).",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "619941b",
            "files_touched": ["backend/app/routes/purchase.py"],
            "severity": "critical"
        },
        {
            "id": "BUG-009",
            "title": "Customer create/update/delete 500 and delete not removing from list",
            "description": "create_customer referenced customer.gstin (non-existent field; model uses gst_no), saved only 5 of 14 fields, and never generated customer_id (NOT NULL). update_customer referenced c.gstin in audit dicts. delete_customer archived (is_archived=True) but never set is_active=False, so deleted customers still appeared in list_customers (filters is_active==True). Fixed: gst_no=customer.gst_no, all 14 CustomerCreate fields saved, customer_id auto-generated (C-0001...), delete sets is_active=False, restore sets is_active=True.",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "d324c49",
            "files_touched": ["backend/app/routes/customers.py"],
            "severity": "critical"
        },
        {
            "id": "BUG-010",
            "title": "Supplier create/update 500 and delete not removing from list",
            "description": "create_supplier referenced supplier.gstin (non-existent field; model uses gst_no), saved only 5 of 14 fields, and never generated supplier_id (NOT NULL). update_supplier referenced s.gstin in audit dicts. delete_supplier archived (is_archived=True) but never set is_active=False, so deleted suppliers still appeared in list_suppliers (filters is_active==True). Fixed: gst_no=supplier.gst_no, all 14 SupplierCreate fields saved, supplier_id auto-generated (SUP-0001...), delete sets is_active=False.",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "286d9f7",
            "files_touched": ["backend/app/routes/suppliers.py"],
            "severity": "critical"
        },
        {
            "id": "BUG-011",
            "title": "Product delete not removing from list",
            "description": "delete_supplier archived (is_archived=True) but never set is_active=False, so deleted products still appeared in list_products (filters is_active==True). Fixed: delete sets is_active=False.",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "7f9f2b3",
            "files_touched": ["backend/app/routes/products.py"],
            "severity": "critical"
        },
        {
            "id": "BUG-012",
            "title": "Employee delete not removing from list",
            "description": "delete_employee archived (is_archived=True) but Employee model had no is_archived column, so _archive_record raised AttributeError. Fixed: added is_archived/archived_at/archived_by columns to Employee model, delete sets is_archived=True, list_employees filters is_archived==False.",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "cf83746",
            "files_touched": ["backend/app/models/employee.py", "backend/app/core/database.py", "backend/app/routes/employees.py"],
            "severity": "critical"
        },
        {
            "id": "BUG-013",
            "title": "Employee create/update 500 - gstin/gst_no field mismatch",
            "description": "create_employee referenced employee.gstin (non-existent field; model uses gst_no), saved only 5 of 14 fields, never generated employee_id. Fix: gst_no=employee.gst_no, all 14 EmployeeCreate fields saved, employee_id auto-generated (EMP-0001...).",
            "status": "approved",
            "approved_at": "2026-11-27T10:00:00+05:30",
            "approved_by": "operator",
            "commit": "7e4590b",
            "files_touched": ["backend/app/routes/employees.py"],
            "severity": "critical"
        }
    ]
}


def _load_seed():
    """Load the bug-fix seed data.

    In development, prefer docs/bug_fixes_registry.json (source of truth).
    In the frozen exe, docs/ is not bundled, so fall back to the embedded
    _SEED_DATA above so the registry is never empty.
    """
    try:
        with open(_SEED_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return _SEED_DATA


def _get_registry(db):
    raw = _get_setting(db, _REGISTRY_KEY)
    seed = _load_seed()
    try:
        data = json.loads(raw) if raw else None
    except Exception:
        data = None
    if not data or not isinstance(data, dict) or "bugs" not in data:
        return seed
    # Merge new bugs from seed into DB registry (for deployed apps where
    # the DB already has an older registry and seed data has new bugs).
    existing_ids = {b.get("id") for b in data.get("bugs", [])}
    seed_bugs = seed.get("bugs", [])
    new_bugs = [b for b in seed_bugs if b.get("id") not in existing_ids]
    if new_bugs:
        data["bugs"].extend(new_bugs)
        _save_registry(db, data)
    return data


def _save_registry(db, registry):
    _set_setting(db, _REGISTRY_KEY, json.dumps(registry, indent=2))


@router.get("/bug-fixes")
def list_bug_fixes(db: Session = Depends(get_db)):
    """Return the bug fix registry (read-only for all roles)."""
    return _get_registry(db)


def _next_bug_id(registry):
    """Return the next BUG-### id (BUG-009, BUG-010, ...)."""
    max_num = 0
    for bug in registry.get("bugs", []):
        bid = bug.get("id", "")
        try:
            num = int(bid.split("-")[1])
            if num > max_num:
                max_num = num
        except (ValueError, IndexError):
            continue
    return f"BUG-{max_num + 1:03d}"


def _new_bug(title, description, severity, files_touched):
    """Build a new pending bug entry."""
    return {
        "id": None,  # filled by caller
        "title": title,
        "description": description or "",
        "status": "pending",
        "approved_at": None,
        "approved_by": None,
        "commit": None,
        "files_touched": files_touched or [],
        "severity": severity or "medium",
    }


@router.post("/bug-fixes")
def create_bug_fix(payload: dict, request: Request, db: Session = Depends(get_db)):
    """Create a new pending bug fix entry. Admin only.

    Body: { title, description?, severity?, files_touched? }
    Returns the created bug with its assigned id (BUG-009, ...).
    """
    _require_admin(request, db)
    user, _role = _request_user_and_role(db, request)

    title = (payload.get("title") or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="title is required")

    registry = _get_registry(db)
    bug_id = _next_bug_id(registry)
    bug = _new_bug(
        title=title,
        description=payload.get("description"),
        severity=payload.get("severity"),
        files_touched=payload.get("files_touched"),
    )
    bug["id"] = bug_id
    registry.setdefault("bugs", []).append(bug)
    _save_registry(db, registry)

    _audit(
        db,
        request,
        "bug_fixes",
        "create",
        record_type="bug_fix",
        old_values=None,
        new_values={"bug_id": bug_id, "title": title, "severity": bug["severity"]},
    )
    db.commit()
    return bug


@router.post("/bug-fixes/{bug_id}/confirm")
def confirm_bug_fix(bug_id: str, request: Request, db: Session = Depends(get_db)):
    """Confirm (approve) a bug fix. Admin only.

    This is the server side of the confirmation popup: once approved, the fix
    is recorded as approved and the corresponding code files become locked
    behind the pre-commit hook.
    """
    _require_admin(request, db)
    user, _role = _request_user_and_role(db, request)
    approved_by = getattr(user, "username", "admin") if user else "admin"

    registry = _get_registry(db)
    for bug in registry.get("bugs", []):
        if bug.get("id") != bug_id:
            continue
        if bug.get("status") == "approved":
            raise HTTPException(status_code=409, detail="Bug fix already approved")
        bug["status"] = "approved"
        bug["approved_at"] = _ist_wall().isoformat()
        bug["approved_by"] = approved_by
        _save_registry(db, registry)
        _audit(
            db,
            request,
            "bug_fixes",
            "confirm",
            record_type="bug_fix",
            old_values={"status": "pending"},
            new_values={"status": "approved", "bug_id": bug_id},
        )
        db.commit()
        return bug
    raise HTTPException(status_code=404, detail="Bug fix not found")
