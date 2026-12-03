"""POST /leaves/{id}/decide must approve/reject a pending leave request.

Run: python -m pytest backend/tests/test_leave_decide.py -v
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import backend.main as m  # noqa: E402
from backend.app.core.security import create_access_token
from backend.app.models import Employee, Leave, User
from backend.app.models.employee import EmployeeStatus, EmployeeType


def _req(token: str | None = None) -> SimpleNamespace:
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return SimpleNamespace(headers=headers, client=None)


def _admin_user(db) -> User:
    u = User(
        username="admin",
        full_name="Admin User",
        hashed_password="x",
        role=EmployeeStatus.ACTIVE,  # placeholder; real role set below
        is_active=True,
    )
    from backend.app.models.user import UserRole

    u.role = UserRole.ADMIN
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _employee(db) -> Employee:
    e = Employee(
        employee_id="EMP-TEST1",
        name="Test Employee",
        employee_type=EmployeeType.FULL_TIME,
        status=EmployeeStatus.ACTIVE,
        salary=10000,
    )
    db.add(e)
    db.commit()
    db.refresh(e)
    return e


def _leave(db, employee_id: int, status: str = "pending") -> Leave:
    start = datetime.now(timezone.utc).replace(microsecond=0)
    end = start + timedelta(days=1)
    l = Leave(
        employee_id=employee_id,
        start_date=start,
        end_date=end,
        leave_type="casual",
        days=1,
        status=status,
    )
    db.add(l)
    db.commit()
    db.refresh(l)
    return l


def test_approve_leave_sets_status_and_approver(db):
    user = _admin_user(db)
    token = create_access_token(data={"sub": user.username})
    emp = _employee(db)
    leave = _leave(db, emp.id)

    result = m.decide_leave(leave.id, {"decision": "approved"}, _req(token), db)

    assert result["decision"] == "approved"
    assert result["id"] == leave.id
    db.expire(leave)
    assert leave.status == "approved"
    assert leave.approved_by == user.id
    assert leave.approved_at is not None


def test_reject_leave_sets_status(db):
    user = _admin_user(db)
    token = create_access_token(data={"sub": user.username})
    emp = _employee(db)
    leave = _leave(db, emp.id)

    result = m.decide_leave(leave.id, {"decision": "rejected"}, _req(token), db)

    assert result["decision"] == "rejected"
    db.expire(leave)
    assert leave.status == "rejected"
    assert leave.approved_by == user.id


def test_leave_not_found_returns_404(db):
    user = _admin_user(db)
    token = create_access_token(data={"sub": user.username})
    try:
        m.decide_leave(999999, {"decision": "approved"}, _req(token), db)
        raise AssertionError("expected HTTPException 404")
    except m.HTTPException as exc:
        assert exc.status_code == 404


def test_already_decided_leave_returns_409(db):
    user = _admin_user(db)
    token = create_access_token(data={"sub": user.username})
    emp = _employee(db)
    leave = _leave(db, emp.id, status="approved")

    try:
        m.decide_leave(leave.id, {"decision": "rejected"}, _req(token), db)
        raise AssertionError("expected HTTPException 409")
    except m.HTTPException as exc:
        assert exc.status_code == 409


def test_invalid_decision_returns_400(db):
    user = _admin_user(db)
    token = create_access_token(data={"sub": user.username})
    emp = _employee(db)
    leave = _leave(db, emp.id)

    try:
        m.decide_leave(leave.id, {"decision": "maybe"}, _req(token), db)
        raise AssertionError("expected HTTPException 400")
    except m.HTTPException as exc:
        assert exc.status_code == 400


def test_no_auth_returns_401(db):
    emp = _employee(db)
    leave = _leave(db, emp.id)
    try:
        m.decide_leave(leave.id, {"decision": "approved"}, _req(None), db)
        raise AssertionError("expected HTTPException 401")
    except m.HTTPException as exc:
        assert exc.status_code == 401
