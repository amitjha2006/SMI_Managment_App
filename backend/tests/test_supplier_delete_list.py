"""Regression test: deleted (archived) supplier must not show in supplier list.

Run: python -m pytest backend/tests/test_supplier_delete_list.py -v
"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import pytest  # noqa: E402

from backend.app import models  # noqa: E402
from backend.app.routes import suppliers  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None, query_params={})


def test_deleted_supplier_not_in_list(db):
    """After delete/archive, the supplier must not appear in list_suppliers."""
    s = models.Supplier(
        supplier_id="SUP-DELIST-1",
        name="Will Be Removed",
        contact_number="9000000004",
    )
    db.add(s)
    db.commit()
    db.refresh(s)

    # Delete (archive) it.
    suppliers.delete_supplier(s.id, _req(), db)
    db.refresh(s)

    assert s.is_archived is True

    # List active suppliers — the deleted one must not appear.
    listed = suppliers.list_suppliers(db)
    ids = [x.id for x in listed]
    assert s.id not in ids, f"archived supplier {s.id} still shows in list"
