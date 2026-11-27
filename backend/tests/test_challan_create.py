"""POST /challans must parse body and return schema-valid response.

create_challan(challan, ...) leaves `challan` untyped so FastAPI never parses
the JSON body, and _challan_dict lacks created_at -> 404/500.

Run: python -m pytest backend/tests/test_challan_create.py -v
"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import backend.main as m  # noqa: E402
from backend.app import models  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None)


def _customer(db):
    c = models.Customer(customer_id="C-RES", name="Rescue Customer", contact_number="9000000003")
    db.add(c)
    db.commit()
    return c


def _product(db):
    p = models.Product(
        product_id="P-RES",
        name="Rescue Product",
        category_id=None,
        hsn_code=None,
        gst_rate=0,
        base_rate_per_kg=0,
    )
    db.add(p)
    db.commit()
    return p


def _packaging_size(db, product_id):
    s = models.PackagingSize(
        product_id=product_id,
        size_name="500g",
        weight_in_kg=0.5,
        rate_per_kg=120,
        packets_per_unit=1,
        threshold_packets=0,
        wrapper_weight_kg=0.008,
        wrapper_material_id=None,
        is_active=True,
    )
    db.add(s)
    db.commit()
    return s


def test_challan_create_parses_body(db):
    """A valid challan payload (customer_id + items) must produce a schema-valid
    response with created_at and challan_date, not a 404/500."""
    _customer(db)
    p = _product(db)
    s = _packaging_size(db, p.id)
    payload = {
        "customer_id": 1,
        "challan_date": "2026-10-15",
        "status": "DRAFT",
        "items": [
            {
                "product_id": p.id,
                "packaging_size_id": s.id,
                "quantity": 10,
                "weight": 5,
                "rate_per_kg": 120,
                "amount": 1200,
            }
        ],
    }
    result = m.create_challan(payload, _req(), db)
    # Schema-required fields present.
    assert "challan_date" in result
    assert "status" in result
    assert "created_at" in result
    assert result["status"] == "draft"


def test_challan_create_returns_data_not_none(db):
    """create_challan must return a dict containing the created challan data,
    not None (untyped body param resolves to None)."""
    _customer(db)
    p = _product(db)
    s = _packaging_size(db, p.id)
    payload = {
        "customer_id": 1,
        "challan_date": "2026-10-15",
        "status": "DRAFT",
        "items": [
            {
                "product_id": p.id,
                "packaging_size_id": s.id,
                "quantity": 10,
                "weight": 5,
                "rate_per_kg": 120,
                "amount": 1200,
            }
        ],
    }
    result = m.create_challan(payload, _req(), db)
    assert isinstance(result, dict)
    assert result is not None
