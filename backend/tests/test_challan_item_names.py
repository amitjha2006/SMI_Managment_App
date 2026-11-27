"""Regression test: challan items carry product_name and size_name.

Run: python -m pytest backend/tests/test_challan_item_names.py -v
"""

import os
import sys
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import pytest  # noqa: E402

import backend.main as m  # noqa: E402
from backend.app import models  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None, query_params={})


def _product(db, name="Test Product"):
    p = models.Product(product_id="P-TEST", name=name, base_rate_per_kg=Decimal("900.00"))
    db.add(p)
    db.commit()
    return p


def _size(db, name="1 kg"):
    s = models.PackagingSize(product_id=1, size_name=name, weight_kg=Decimal("1"))
    db.add(s)
    db.commit()
    return s


def _customer(db, name="Pack Customer"):
    c = models.Customer(customer_id="C-PACK", name=name, contact_number="9000000001")
    db.add(c)
    db.commit()
    return c


def _confirmed_challan(db, customer, total=Decimal("225")):
    ch = models.SalesChallan(
        challan_number="CH-PACK-1",
        challan_date=datetime(2026, 10, 15, 10, 0, 0),
        customer_id=customer.id,
        status=m.ChallanStatus.CONFIRMED,
        total_price=total,
        outstanding_amount=total,
        paid_amount=Decimal("0"),
    )
    db.add(ch)
    db.commit()
    db.refresh(ch)
    return ch


def test_challan_items_carry_product_and_size_names(db):
    """Draft challan items must freeze product_name and size_name at creation."""
    customer = _customer(db)
    product = _product(db)
    size = models.PackagingSize(product_id=product.id, size_name="1 kg", weight_in_kg=Decimal("1"))
    db.add(size)
    db.commit()
    db.refresh(size)

    payload = {
        "challan_number": "CH-PACK-2",
        "challan_date": datetime(2026, 10, 15, 11, 0, 0).isoformat(),
        "customer_id": customer.id,
        "status": "draft",
        "total_price": Decimal("900.00"),
        "outstanding_amount": Decimal("900.00"),
        "paid_amount": Decimal("0"),
        "items": [
            {
                "product_id": product.id,
                "packaging_size_id": size.id,
                "quantity": 1,
                "weight": Decimal("1"),
                "rate_per_kg": Decimal("900.00"),
                "amount": Decimal("900.00"),
            }
        ],
    }

    ch = m.create_challan(payload, _req(), db)

    items = ch["items"] if isinstance(ch, dict) else None
    assert items, "challan should have items"
    item = items[0]
    assert item.product_name == "Test Product", f"got {item.product_name!r}"
    assert item.size_name == "1 kg", f"got {item.size_name!r}"
