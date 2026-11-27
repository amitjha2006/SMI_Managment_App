"""POST /employees must accept EmployeeCreate input and return EmployeeSchema.

create_employee(employee: EmployeeSchema) uses the response schema as input:
EmployeeSchema.employee_id is a required int frontend never sends -> 422.
It also sets role=employee.role (model column is employee_type) and
basic_salary=employee.basic_salary (model column is salary), plus never sets
nullable=False employee_id -> IntegrityError.

Run: python -m pytest backend/tests/test_employee_create_input.py -v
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


def test_employee_create_generates_employee_id(db):
    """Frontend sends name + employee_type + salary but no employee_id; the
    create endpoint must generate an EMP-XXXX employee_id and map fields
    to the real model columns (employee_type, salary)."""
    payload = {
        "name": "Ravi Kumar",
        "employee_type": "full_time",
        "salary": 15000,
        "contact_number": "9000000002",
    }
    created = m.create_employee(payload, _req(), db)
    # employee_id must have been generated.
    assert created.employee_id, "expected an auto-generated employee_id"
    assert created.employee_type == "full_time"
    assert float(created.salary) == 15000
    assert created.name == "Ravi Kumar"


def test_employee_create_response_is_schema_valid(db):
    """Response must be EmployeeSchema-shaped so FastAPI serializes cleanly."""
    payload = {"name": "Sita Devi", "employee_type": "part_time", "salary": 12000}
    created = m.create_employee(payload, _req(), db)
    for field in ("id", "employee_id", "name", "employee_type", "salary"):
        assert hasattr(created, field), f"missing response field {field}"
