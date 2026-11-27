"""Regression pins for supplier create/update bugs.

Bug: create_supplier references supplier.gstin but the schema/model field is
gst_no, causing AttributeError (HTTP 500) on supplier creation.
Bug: update_supplier references s.gstin in the old-values audit dict, causing
AttributeError (HTTP 500) on supplier update.

Run: python -m pytest backend/tests/test_supplier_crud.py -v
"""

import os
import sys
from decimal import Decimal
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import pytest  # noqa: E402

from backend.app import models  # noqa: E402
from backend.app.routes import suppliers  # noqa: E402


def _req(reason=None):
    qp = {"reason": reason} if reason else {}
    return SimpleNamespace(headers={}, client=None, query_params=qp)


def test_create_supplier_saves_all_fields(db):
    """Creating a supplier must not 500 on gstin/gst_no field mismatch."""
    payload = suppliers.SupplierCreate(
        name="Test Supplier",
        company_name="Test Co",
        gst_no="GST123",
        pan_no="ABCDE1234F",
        contact_number="9876543210",
        contact_number_2="9876543211",
        email="test@supplier.com",
        address="123 Test Street",
        account_no="ACC123456",
        ifsc_code="TESTB0001",
        bank_detail="Test Bank",
        cash=Decimal("100.00"),
        notes="Test notes",
        opening_balance=Decimal("500.00"),
    )
    s = suppliers.create_supplier(payload, _req(), db)
    db.refresh(s)

    assert s.id is not None
    assert s.name == "Test Supplier"
    assert s.company_name == "Test Co"
    assert s.gst_no == "GST123"
    assert s.pan_no == "ABCDE1234F"
    assert s.contact_number == "9876543210"
    assert s.contact_number_2 == "9876543211"
    assert s.email == "test@supplier.com"
    assert s.address == "123 Test Street"
    assert s.account_no == "ACC123456"
    assert s.ifsc_code == "TESTB0001"
    assert s.bank_detail == "Test Bank"
    assert s.cash == Decimal("100.00")
    assert s.notes == "Test notes"
    assert s.opening_balance == Decimal("500.00")
    assert s.is_active is True


def test_update_supplier_changes_fields(db):
    """Updating a supplier must not 500 on gstin/gst_no field mismatch."""
    s = models.Supplier(
        supplier_id="SUP-UPD-1",
        name="Original Name",
        contact_number="9000000001",
        gst_no="OLDGST",
        address="Old Address",
    )
    db.add(s)
    db.commit()
    db.refresh(s)

    update = suppliers.SupplierUpdate(
        name="Updated Name",
        gst_no="NEWGST",
        address="New Address",
        opening_balance=Decimal("250.00"),
    )
    result = suppliers.update_supplier(s.id, update, _req(reason="fix address"), db)
    db.refresh(s)

    assert result.name == "Updated Name"
    assert result.gst_no == "NEWGST"
    assert result.address == "New Address"
    assert result.opening_balance == Decimal("250.00")
    # Unchanged fields preserved.
    assert result.contact_number == "9000000001"
