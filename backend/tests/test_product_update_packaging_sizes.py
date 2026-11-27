"""Regression test: update_product must add new pack sizes to an existing product.

The frontend "Edit product & pack sizes" modal calls addPackSize() which
should PUT /products/{id} with packaging_sizes, but update_product ignores
packaging_sizes entirely — so adding a pack size to an existing product
does nothing (and the old frontend bug sent POST /products, which creates
a brand-new product instead).

Run: python -m pytest backend/tests/test_product_update_packaging_sizes.py -v
"""

import os
import sys

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

from decimal import Decimal
from types import SimpleNamespace

from backend.app import models  # noqa: E402
from backend.app.routes.products import update_product  # noqa: E402
from backend.app.schemas import ProductUpdate  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None, query_params={"reason": "add pack size"})


def _product(db, name="Test Product"):
    p = models.Product(
        product_id="P-PACK",
        name=name,
        category_id=None,
        base_rate_per_kg=100,
        gst_rate=0,
        hsn_code=None,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    # Pre-existing pack size
    ps = models.PackagingSize(
        product_id=p.id,
        size_name="250g",
        weight_in_kg=Decimal("0.25"),
        rate_per_kg=Decimal("900.00"),
        packets_per_unit=1,
        is_active=True,
    )
    db.add(ps)
    db.commit()
    return p


def test_update_product_adds_new_pack_size(db):
    """Adding a pack size via update_product must create a new PackagingSize row."""
    p = _product(db)
    before = {s.size_name for s in p.packaging_sizes}
    assert before == {"250g"}

    res = update_product(
        p.id,
        ProductUpdate(
            name="Test Product",
            packaging_sizes=[
                {
                    "size_name": "500g",
                    "weight_in_kg": Decimal("0.5"),
                    "rate_per_kg": Decimal("1800.00"),
                    "packets_per_unit": 1,
                }
            ],
        ),
        _req(),
        db,
    )
    print(f"DEBUG: res.packaging_sizes = {[(s.id, s.size_name) for s in res.packaging_sizes]}")

    # The new size must be present.
    names = {s.size_name for s in res.packaging_sizes}
    assert names == {"250g", "500g"}, f"got {names}"

    new_size = next(s for s in res.packaging_sizes if s.size_name == "500g")
    assert new_size.weight_in_kg == Decimal("0.5")
    assert new_size.rate_per_kg == Decimal("1800.00")
