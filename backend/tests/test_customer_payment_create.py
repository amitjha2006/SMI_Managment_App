"""Regression tests for create_customer_payment.

Run: python -m pytest backend/tests/test_customer_payment_create.py -v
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


def _customer(db, name="Pay Customer"):
    c = models.Customer(customer_id="C-PAY", name=name, contact_number="9000000001")
    db.add(c)
    db.commit()
    return c


def _confirmed_challan(db, customer, total=Decimal("2000")):
    ch = models.SalesChallan(
        challan_number="CH-PAY-1",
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


def test_create_customer_payment_records_all_fields(db):
    """Creating a customer payment must record all fields without 500."""
    customer = _customer(db)
    ch = _confirmed_challan(db, customer)

    pay = m.create_customer_payment(
        {
            "challan_id": ch.id,
            "amount": Decimal("500"),
            "payment_date": datetime(2026, 10, 15, 11, 0, 0).date().isoformat(),
            "payment_mode": "cash",
            "transaction_ref": "TXN123",
            "notes": "cash received",
        },
        _req(),
        db,
    )
    db.refresh(ch)

    assert pay["amount"] == Decimal("500")
    assert pay["challan_id"] == ch.id
    assert pay["payment_mode"] == "cash"
    assert ch.paid_amount == Decimal("500")
    assert ch.outstanding_amount == Decimal("1500")
    assert ch.status == m.ChallanStatus.PARTIALLY_PAID
