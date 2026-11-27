"""Regression pins for bugs fixed on combine-bugfixes (commit 619941b).

Each test would FAIL if the original bug regressed. Run:
    python -m pytest backend/tests/test_regression_fixes.py -v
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


def _req(reason=None):
    qp = {"reason": reason} if reason else {}
    return SimpleNamespace(headers={}, client=None, query_params=qp)


def _customer(db, name="Reg Customer"):
    c = models.Customer(customer_id="C-REG", name=name, contact_number="9000000001")
    db.add(c)
    db.commit()
    return c


def _confirmed_challan(db, customer, total=Decimal("2000")):
    ch = models.SalesChallan(
        challan_number="CH-REG-1",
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


# ---------------------------------------------------------------------------
# Bug 5: create_customer_payment crashed with Decimal - float TypeError when
#        amount arrived as a raw float (HTTP layer passes floats). Fix: D(str()).
# ---------------------------------------------------------------------------
def test_create_payment_float_amount_does_not_crash(db):
    """HTTP passes amount as float; route must not raise TypeError."""
    customer = _customer(db)
    ch = _confirmed_challan(db, customer)

    # Simulate the HTTP layer sending amount as a JSON float, not a string.
    pay = m.create_customer_payment(
        {
            "challan_id": ch.id,
            "amount": 500.0,  # float -> previously: Decimal("500") - float => TypeError
            "payment_date": datetime(2026, 10, 15, 11, 0, 0).date().isoformat(),
            "payment_mode": "cash",
        },
        _req(),
        db,
    )
    assert pay["amount"] == 500.0

    db.refresh(ch)
    assert ch.paid_amount == Decimal("500"), ch.paid_amount
    assert ch.outstanding_amount == Decimal("1500"), ch.outstanding_amount


# ---------------------------------------------------------------------------
# Bug 6: update_challan_status (set_challan_status) set non-existent boolean
#        columns `dispatched`/`delivered`; model only has dispatched_at /
#        delivered_at datetimes. Fix: write timestamps, not booleans.
# ---------------------------------------------------------------------------
def test_set_status_dispatched_sets_timestamp_not_boolean(db):
    customer = _customer(db)
    ch = _confirmed_challan(db, customer)

    m.set_challan_status(
        ch.id, {"status": "dispatched"}, _req(reason="dispatched to customer"), db
    )
    db.refresh(ch)

    assert ch.status == m.ChallanStatus.DISPATCHED
    assert ch.dispatched_at is not None, "dispatched_at must be set"
    # The model has NO boolean `dispatched` column; asserting its absence
    # guards against the old bogus-line regression.
    assert not hasattr(ch, "dispatched"), "no dispatched boolean column exists"


def test_set_status_delivered_sets_timestamp_not_boolean(db):
    customer = _customer(db)
    ch = _confirmed_challan(db, customer)

    # Deliver straight from confirmed (skip dispatched) to hit the DELIVERED
    # branch independently.
    m.set_challan_status(
        ch.id, {"status": "delivered"}, _req(reason="delivered to customer"), db
    )
    db.refresh(ch)

    assert ch.status == m.ChallanStatus.DELIVERED
    assert ch.delivered_at is not None, "delivered_at must be set"
    assert not hasattr(ch, "delivered"), "no delivered boolean column exists"
