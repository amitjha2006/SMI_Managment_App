"""Regression test for supplier delete/archive.

Run: python -m pytest backend/tests/test_supplier_delete.py -v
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


def test_delete_supplier_archives_it(db):
    """Deleting a supplier must soft-delete it (is_archived=True), not raise 500."""
    s = models.Supplier(
        supplier_id="SUP-DEL-1",
        name="To Be Deleted",
        contact_number="9000000001",
    )
    db.add(s)
    db.commit()
    db.refresh(s)

    result = suppliers.delete_supplier(s.id, _req(), db)
    db.refresh(s)

    assert result["status"] == "archived"
    assert result["id"] == s.id
    assert s.is_archived is True
    assert s.archived_at is not None
