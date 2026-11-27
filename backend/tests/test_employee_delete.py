"""Regression test: product delete archives and removes from list.

Run: python -m pytest backend/tests/test_product_delete.py -v
"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import pytest  # noqa: E402

from backend.app import models  # noqa: E402
from backend.app.routes import employees  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None, query_params={"reason": "delete employee"})


def _employee(db, name="Delete Employee"):
    e = models.Employee(
        employee_id="EMP-DEL",
        name=name,
        employee_type=models.EmployeeType.FULL_TIME,
        phone="9000000001",
    )
    db.add(e)
    db.commit()
    db.refresh(e)
    return e


def test_delete_employee_archives_and_removes_from_list(db):
    """Deleting (archiving) an employee must set is_archived=True and remove from list."""
    e = _employee(db)

    result = employees.archive_employee(e.id, _req(), db)
    db.refresh(e)

    assert result["status"] == "archived"
    assert result["id"] == e.id
    assert e.is_archived is True

    # List active employees — the deleted one must not appear.
    listed = employees.list_employees(db)
    ids = [x.id for x in listed]
    assert e.id not in ids, f"archived employee {e.id} still shows in list"
