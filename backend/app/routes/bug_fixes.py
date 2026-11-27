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


def _load_seed():
    try:
        with open(_SEED_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"version": 1, "bugs": []}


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
