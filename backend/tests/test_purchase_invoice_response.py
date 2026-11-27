"""POST /purchase-invoices must return a schema-valid response.

create_purchase_invoice builds an inline response dict instead of using the
PurchaseInvoiceSchema response model, so it omits schema-required fields
(payment_status, is_confirmed, items[].created_at). Rows ARE saved but the
client gets HTTP 500 (fastapi.exceptions.ResponseValidationError).

Run: python -m pytest backend/tests/test_purchase_invoice_response.py -v
"""

import os
import sys
from decimal import Decimal
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import pytest  # noqa: E402

import backend.main as m  # noqa: E402
from backend.app import models  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None)


def _supplier(db):
    s = models.Supplier(supplier_id="S-RES", name="Response Supplier", contact_number="9000000001")
    db.add(s)
    db.commit()
    return s


def _material(db, code, name):
    mat = models.RawMaterial(material_id=code, name=name, unit="kg", current_stock=Decimal("0"))
    db.add(mat)
    db.commit()
    return mat


def test_purchase_invoice_response_has_required_fields(db):
    """Create response carries every PurchaseInvoiceSchema-required field so
    FastAPI can serialize it (no ResponseValidationError -> HTTP 500)."""
    s = _supplier(db)
    mat = _material(db, "RM-RES", "Response Material")
    payload = {
        "supplier_id": s.id,
        "invoice_date": "2026-10-15T10:00:00",
        "items": [{"raw_material_id": mat.id, "quantity": 100, "rate": 10, "gst_percent": 0}],
    }
    data = m.create_purchase_invoice(payload, _req(), db)
    # Schema-required fields present on the header.
    assert "payment_status" in data
    assert "is_confirmed" in data
    assert "items" in data
    # Schema-required field on every item row.
    assert "created_at" in data["items"][0]


def test_purchase_invoice_row_is_saved(db):
    """Data IS persisted even though the response 500s; confirm the row
    exists so a fix only repairs the response, not a double-write."""
    s = _supplier(db)
    mat = _material(db, "RM-RS2", "Response Material 2")
    payload = {
        "supplier_id": s.id,
        "invoice_date": "2026-10-15T10:00:00",
        "items": [{"raw_material_id": mat.id, "quantity": 100, "rate": 10, "gst_percent": 0}],
    }
    data = m.create_purchase_invoice(payload, _req(), db)
    db.rollback()
    inv = db.query(models.PurchaseInvoice).first()
    assert inv is not None
    assert inv.supplier_id == s.id
