"""Regression tests for customer create/update.

Run: python -m pytest backend/tests/test_customer_crud.py -v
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
from backend.app import schemas  # noqa: E402
from backend.app.routes import customers  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None, query_params={})


def _customer_data(db):
    c = models.Customer(
        customer_id="C-CRUD",
        name="Existing Customer",
        contact_number="9000000000",
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


def test_create_customer_saves_gst_no(db):
    """Creating a customer must save gst_no (not crash on gstin)."""
    payload = schemas.CustomerCreate(
        name="Test Customer",
        company_name="Test Co",
        gst_no="GST123",
        pan_no="ABCDE1234F",
        contact_number="9876543210",
        contact_number_2="9876543211",
        email="test@customer.com",
        address="123 Test Street",
        account_no="ACC123456",
        ifsc_code="TESTB0001",
        bank_detail="Test Bank",
        cash=Decimal("100.00"),
        notes="Test notes",
        opening_balance=Decimal("500.00"),
    )
    c = customers.create_customer(payload, _req(), db)
    db.refresh(c)

    assert c.id is not None
    assert c.name == "Test Customer"
    assert c.company_name == "Test Co"
    assert c.gst_no == "GST123"
    assert c.pan_no == "ABCDE1234F"
    assert c.contact_number == "9876543210"
    assert c.contact_number_2 == "9876543211"
    assert c.email == "test@customer.com"
    assert c.address == "123 Test Street"
    assert c.account_no == "ACC123456"
    assert c.ifsc_code == "TESTB0001"
    assert c.bank_detail == "Test Bank"
    assert c.cash == Decimal("100.00")
    assert c.notes == "Test notes"
    assert c.opening_balance == Decimal("500.00")
    assert c.is_active is True


def test_update_customer_changes_fields(db):
    """Updating a customer must not 500 on gstin/gst_no field mismatch."""
    c = _customer_data(db)

    update = schemas.CustomerUpdate(
        name="Updated Name",
        gst_no="NEWGST",
        address="New Address",
        opening_balance=Decimal("250.00"),
    )
    result = customers.update_customer(c.id, update, _req(), db)
    db.refresh(c)

    assert result.name == "Updated Name"
    assert result.gst_no == "NEWGST"
    assert result.address == "New Address"
    assert result.opening_balance == Decimal("250.00")
    # Unchanged fields preserved.
    assert result.contact_number == "9000000000"
