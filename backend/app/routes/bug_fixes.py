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
    if not raw:
        return _load_seed()
    try:
        data = json.loads(raw)
        if isinstance(data, dict) and "bugs" in data:
            return data
    except Exception:
        pass
    return _load_seed()


def _save_registry(db, registry):
    _set_setting(db, _REGISTRY_KEY, json.dumps(registry, indent=2))


@router.get("/bug-fixes")
def list_bug_fixes(db: Session = Depends(get_db)):
    """Return the bug fix registry (read-only for all roles)."""
    return _get_registry(db)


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
