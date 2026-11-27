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
