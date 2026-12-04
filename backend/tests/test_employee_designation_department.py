"""Verify designation/department are saved on create and survive edits.

Run: python -m pytest backend/tests/test_employee_designation_department.py -v
"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import backend.main as m  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None)


def test_designation_department_saved_on_create(db):
    """Create employee with designation+department; both must persist."""
    payload = {
        "name": "Test Worker",
        "employee_type": "full_time",
        "salary": 15000,
        "designation": "Supervisor",
        "department": "Production",
    }
    created = m.create_employee(payload, _req(), db)
    assert created.designation == "Supervisor", f"expected Supervisor, got {created.designation}"
    assert created.department == "Production", f"expected Production, got {created.department}"


def test_designation_department_survive_two_edits(db):
    """Create employee, then edit twice changing designation/department; no error."""
    payload = {
        "name": "Edit Worker",
        "employee_type": "part_time",
        "salary": 12000,
        "designation": "Helper",
        "department": "Packing",
    }
    created = m.create_employee(payload, _req(), db)
    emp_id = created.id

    # First edit
    updated1 = m.update_employee(
        emp_id,
        {"designation": "Senior Helper", "department": "Packing"},
        _req(),
        db,
    )
    assert updated1.designation == "Senior Helper"
    assert updated1.department == "Packing"

    # Second edit
    updated2 = m.update_employee(
        emp_id,
        {"designation": "Lead Helper", "department": "Quality"},
        _req(),
        db,
    )
    assert updated2.designation == "Lead Helper", f"expected Lead Helper, got {updated2.designation}"
    assert updated2.department == "Quality", f"expected Quality, got {updated2.department}"

    # Fetch fresh to confirm persisted in DB
    fresh = m.get_employee(emp_id, db)
    assert fresh.designation == "Lead Helper"
    assert fresh.department == "Quality"
