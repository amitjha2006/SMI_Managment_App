"""Regression test: employee update works without employee_id in body.

Run: python -m pytest backend/tests/test_employee_update.py -v
"""

import os
import sys
from decimal import Decimal
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import pytest  # noqa: E402

from backend.app import models  # noqa: E402
from backend.app.routes import employees  # noqa: E402
from backend.app.schemas import EmployeeUpdate  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None, query_params={"reason": "update employee"})


def _employee(db, name="Edit Employee"):
    e = models.Employee(
        employee_id="EMP-UPD",
        name=name,
        employee_type=models.EmployeeType.FULL_TIME,
        phone="9000000001",
    )
    db.add(e)
    db.commit()
    db.refresh(e)
    return e


def test_update_employee_without_employee_id(db):
    """Updating an employee via PUT should not require employee_id in body."""
    e = _employee(db)

    result = employees.update_employee(
        e.id,
        EmployeeUpdate(name="Updated Name"),
        _req(),
        db,
    )

    assert result.name == "Updated Name"
    assert result.employee_id == "EMP-UPD"  # unchanged
    assert e.name == "Updated Name"


def test_update_employee_blank_email_no_unique_violation(db):
    """Blank email from edit form must not violate UNIQUE(email).
    Empty string from blank form fields is skipped so existing value is kept."""
    # First employee with an email
    e1 = models.Employee(
        employee_id="EMP-E1",
        name="First",
        employee_type=models.EmployeeType.FULL_TIME,
        email="first@test.com",
    )
    # Second employee (the one we'll update) - email blank
    e2 = models.Employee(
        employee_id="EMP-E2",
        name="Second",
        employee_type=models.EmployeeType.FULL_TIME,
        email=None,
    )
    db.add_all([e1, e2])
    db.commit()
    db.refresh(e2)

    # Update e2 with blank email (from empty form field) - must not raise IntegrityError
    result = employees.update_employee(
        e2.id,
        EmployeeUpdate(name="Second Updated", email=""),
        _req(),
        db,
    )

    assert result.name == "Second Updated"
    # email should stay None (blank skipped), not '' which would violate UNIQUE
    assert result.email is None
