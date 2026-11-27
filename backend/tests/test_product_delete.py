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
from backend.app.routes import products  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None, query_params={"reason": "delete product"})


def _product(db, name="Delete Product"):
    p = models.Product(
        product_id="P-DEL",
        name=name,
        category_id=None,
        base_rate_per_kg=100,
        gst_rate=0,
        hsn_code=None,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def test_delete_product_archives_and_removes_from_list(db):
    """Deleting a product must set is_active=False so it disappears from list."""
    p = _product(db)

    result = products.delete_product(p.id, _req(), db)
    db.refresh(p)

    assert result["status"] == "archived"
    assert result["id"] == p.id
    assert p.is_archived is True
    assert p.is_active is False, "delete_product must set is_active=False"

    # List active products — the deleted one must not appear.
    listed = products.list_products(db)
    ids = [x.id for x in listed]
    assert p.id not in ids, f"archived product {p.id} still shows in list"
