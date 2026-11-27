"""HTTP-layer verification of payment archive/restore + challan balance reversal.

Covers the UI-level flow the frontend drives via /customer-payments/{id}:
  create -> archive (balance reverses) -> restore (balance restored).

Playwright is not installed in this repo, so this exercises the route
functions directly (same functions the HTTP layer calls) against an
in-memory database, mirroring test_change_note_flow.py.

Run: python -m pytest backend/tests/test_payment_archive_restore_balance.py -v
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
from fastapi import HTTPException  # noqa: E402

import backend.main as m  # noqa: E402
from backend.app import models  # noqa: E402
from backend.app.routes.sales import restore_customer_payment  # noqa: E402


def _req(reason=None):
    qp = {"reason": reason} if reason else {}
    return SimpleNamespace(headers={}, client=None, query_params=qp)


def _customer(db, name="Archive Customer"):
    c = models.Customer(customer_id="C-ARC", name=name, contact_number="9000000001")
    db.add(c)
    db.commit()
    return c


def _confirmed_challan(db, customer, total=Decimal("2000")):
    ch = models.SalesChallan(
        challan_number="CH-ARC-1",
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


def test_create_then_archive_reverses_balance(db):
    """Archive must reverse the payment's effect on paid/outstanding."""
    customer = _customer(db)
    ch = _confirmed_challan(db, customer)

    # Create a ₹500 payment: outstanding drops 2000->1500, paid rises 0->500.
    pay = m.create_customer_payment(
        {
            "challan_id": ch.id,
            "amount": Decimal("500"),
            "payment_date": datetime(2026, 10, 15, 11, 0, 0).date().isoformat(),
            "payment_mode": "cash",
        },
        _req(),
        db,
    )
    db.refresh(ch)
    assert ch.paid_amount == Decimal("500"), ch.paid_amount
    assert ch.outstanding_amount == Decimal("1500"), ch.outstanding_amount

    # Archive: paid drops 500->0, outstanding rises 1500->2000.
    m.delete_payment(pay["id"], _req(reason="duplicate receipt"), db)
    db.refresh(ch)
    pay = (
        db.query(models.CustomerPayment)
        .filter(models.CustomerPayment.id == pay["id"])
        .one()
    )
    assert pay.is_archived is True
    assert ch.paid_amount == Decimal("0"), ch.paid_amount
    assert ch.outstanding_amount == Decimal("2000"), ch.outstanding_amount


def test_restore_reapplies_balance(db):
    """Restore must undo the archive: paid rises, outstanding falls."""
    customer = _customer(db)
    ch = _confirmed_challan(db, customer)

    pay = m.create_customer_payment(
        {
            "challan_id": ch.id,
            "amount": Decimal("500"),
            "payment_date": datetime(2026, 10, 15, 11, 0, 0).date().isoformat(),
            "payment_mode": "cash",
        },
        _req(),
        db,
    )
    m.delete_payment(pay["id"], _req(reason="duplicate receipt"), db)

    # Restore: paid rises 0->500, outstanding falls 2000->1500.
    restore_customer_payment(pay["id"], _req(reason="restoring it"), db)
    db.refresh(ch)
    pay = (
        db.query(models.CustomerPayment)
        .filter(models.CustomerPayment.id == pay["id"])
        .one()
    )
    assert pay.is_archived is False
    assert pay.archive_reason is None
    assert ch.paid_amount == Decimal("500"), ch.paid_amount
    assert ch.outstanding_amount == Decimal("1500"), ch.outstanding_amount
