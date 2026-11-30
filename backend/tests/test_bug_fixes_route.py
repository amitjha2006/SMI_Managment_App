"""Tests for the bug fix registry + confirmation endpoint.

Run: python -m pytest backend/tests/test_bug_fixes_route.py -v
"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from backend.app import models  # noqa: E402
from backend.app.core.database import SessionLocal  # noqa: E402
from backend.app.core.security import create_access_token  # noqa: E402
from backend.app.core.shared import _get_setting, _set_setting  # noqa: E402
from backend.app.routes import bug_fixes  # noqa: E402

PENDING_BUG = {
    "id": "BUG-TEST",
    "title": "Temporary pending fix",
    "description": "Used only by tests.",
    "status": "pending",
    "approved_at": None,
    "approved_by": None,
    "commit": "test",
    "files_touched": ["backend/app/routes/sales.py"],
    "severity": "low",
}


def _seed_pending(db):
    _set_setting(db, bug_fixes._REGISTRY_KEY, __import__("json").dumps(
        {"version": 1, "bugs": [PENDING_BUG]}
    ))
    db.commit()


def _req(db, role="admin"):
    u = models.User(username="bf_" + role, hashed_password="x", role=role, is_active=True)
    db.add(u)
    db.commit()
    token = create_access_token(data={"sub": u.username})
    return SimpleNamespace(
        headers={"Authorization": "Bearer " + token},
        client=None,
        query_params={},
    ), u


def test_list_bug_fixes_returns_all(db):
    data = bug_fixes.list_bug_fixes(db)
    assert "bugs" in data
    ids = {b["id"] for b in data["bugs"]}
    expected = {"BUG-001", "BUG-002", "BUG-003", "BUG-004", "BUG-005", "BUG-006", "BUG-007", "BUG-008", "BUG-009", "BUG-010", "BUG-011", "BUG-012", "BUG-013"}
    assert expected <= ids
    # All pre-seeded bugs are approved.
    for b in data["bugs"]:
        if b["id"].startswith("BUG-0"):
            assert b["status"] == "approved", b


def test_confirm_bug_fix_requires_admin(db):
    req_viewer, _ = _req(db, "viewer")
    with pytest.raises(HTTPException) as err:
        bug_fixes.confirm_bug_fix("BUG-001", req_viewer, db)
    assert err.value.status_code == 403


def test_confirm_bug_fix_already_approved_is_409(db):
    req_admin, _ = _req(db)
    with pytest.raises(HTTPException) as err:
        bug_fixes.confirm_bug_fix("BUG-001", req_admin, db)
    assert err.value.status_code == 409


def test_confirm_bug_fix_unknown_is_404(db):
    req_admin, _ = _req(db)
    with pytest.raises(HTTPException) as err:
        bug_fixes.confirm_bug_fix("BUG-999", req_admin, db)
    assert err.value.status_code == 404


def test_confirm_bug_fix_approves_pending(db):
    _seed_pending(db)
    req_admin, admin = _req(db)
    before = bug_fixes.list_bug_fixes(db)
    assert before["bugs"][0]["status"] == "pending"

    result = bug_fixes.confirm_bug_fix("BUG-TEST", req_admin, db)
    assert result["status"] == "approved"
    assert result["approved_by"] == admin.username
    assert result["approved_at"] is not None

    after = bug_fixes.list_bug_fixes(db)
    assert after["bugs"][0]["status"] == "approved"


def test_create_bug_fix_requires_admin(db):
    req_viewer, _ = _req(db, "viewer")
    with pytest.raises(HTTPException) as err:
        bug_fixes.create_bug_fix(
            {"title": "New bug", "description": "x", "severity": "high", "files_touched": []},
            req_viewer,
            db,
        )
    assert err.value.status_code == 403


def test_create_bug_fix_title_required(db):
    req_admin, _ = _req(db)
    with pytest.raises(HTTPException) as err:
        bug_fixes.create_bug_fix(
            {"title": "", "description": "x", "severity": "high", "files_touched": []},
            req_admin,
            db,
        )
    assert err.value.status_code == 400


def test_create_bug_fix_gets_next_id_and_is_pending(db):
    req_admin, admin = _req(db)
    # Compute expected next ID from current registry instead of hardcoding.
    listed_before = bug_fixes.list_bug_fixes(db)
    existing_ids = {b["id"] for b in listed_before["bugs"] if b["id"].startswith("BUG-")}
    next_num = max(int(i[4:]) for i in existing_ids) + 1 if existing_ids else 1
    expected_id = f"BUG-{next_num:03d}"

    result = bug_fixes.create_bug_fix(
        {
            "title": "Newly found bug",
            "description": "Found during QA",
            "severity": "high",
            "files_touched": ["frontend/pages/new-page.html"],
        },
        req_admin,
        db,
    )
    assert result["id"] == expected_id, result
    assert result["status"] == "pending"
    assert result["title"] == "Newly found bug"
    assert result["severity"] == "high"
    assert result["files_touched"] == ["frontend/pages/new-page.html"]
    assert result["approved_at"] is None
    assert result["approved_by"] is None

    # It shows up in the list.
    listed = bug_fixes.list_bug_fixes(db)
    ids = {b["id"] for b in listed["bugs"]}
    assert expected_id in ids
    new_bug = next(b for b in listed["bugs"] if b["id"] == expected_id)
    assert new_bug["status"] == "pending"
    assert new_bug["approved_by"] is None
