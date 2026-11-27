"""Regression test: customer delete/archive removes from list.

Run: python -m pytest backend/tests/test_customer_delete.py -v
"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import pytest  # noqa: E402

from backend.app import models  # noqa: E402
from backend.app.routes import customers  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None, query_params={})


def test_delete_customer_archives_and_hides_from_list(db):
    """Deleting a customer must set is_active=False so it no longer shows in list_customers."""
    c = models.Customer(
        customer_id="CUST-DEL-1",
        name="To Be Deleted",
        contact_number="9000000001",
    )
    db.add(c)
    db.commit()
    db.refresh(c)

    result = customers.delete_customer(c.id, _req(), db)
    db.refresh(c)

    assert result["status"] == "archived"
    assert result["id"] == c.id
    assert c.is_archived is True
    assert c.is_active is False

    # Deleted customer must NOT show in list_customers.
    listed = customers.list_customers(db)
    ids = [x.id for x in listed]
    assert c.id not in ids, f"archived customer {c.id} still shows in customer list"
