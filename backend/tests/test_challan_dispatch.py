"""Regression test: dispatch a challan.

Run: python -m pytest backend/tests/test_challan_dispatch.py -v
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


def _customer(db, name="Dispatch Customer"):
    c = models.Customer(customer_id="C-DISP", name=name, contact_number="9000000001")
    db.add(c)
    db.commit()
    return c


def _confirmed_challan(db, customer, total=Decimal("2000")):
    ch = models.SalesChallan(
        challan_number="CH-DISP-1",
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


def test_dispatch_sets_dispatched_at(db):
    """Dispatching a confirmed challan must set dispatched_at."""
    customer = _customer(db)
    ch = _confirmed_challan(db, customer)

    result = m.set_challan_status(
        ch.id, {"status": "dispatched"}, _req(reason="dispatched to customer"), db
    )
    db.refresh(ch)

    assert ch.status == m.ChallanStatus.DISPATCHED
    assert ch.dispatched_at is not None, "dispatched_at must be set"


def test_dispatch_route_sets_transporter_and_vehicle(db):
    """POST /challans/{id}/dispatch sets transporter, vehicle_no, dispatched_at."""
    customer = _customer(db)
    ch = _confirmed_challan(db, customer)

    result = m.dispatch_challan(
        ch.id,
        {
            "dispatch_date": "2026-10-16",
            "transporter": "ABC Transport",
            "vehicle_no": "MH12AB1234",
        },
        _req(reason="dispatched to customer"),
        db,
    )
    db.refresh(ch)

    assert ch.status == m.ChallanStatus.DISPATCHED
    assert ch.dispatched_at is not None
    assert ch.transporter == "ABC Transport"
    assert ch.vehicle_no == "MH12AB1234"


def test_deliver_route_sets_delivered_at(db):
    """POST /challans/{id}/deliver sets delivered_at and status DELIVERED."""
    customer = _customer(db)
    ch = models.SalesChallan(
        challan_number="CH-DEL-1",
        challan_date=datetime(2026, 10, 15, 10, 0, 0),
        customer_id=customer.id,
        status=m.ChallanStatus.DISPATCHED,
        total_price=Decimal("2000"),
        outstanding_amount=Decimal("2000"),
        paid_amount=Decimal("0"),
        dispatched_at=datetime(2026, 10, 16, 10, 0, 0),
    )
    db.add(ch)
    db.commit()
    db.refresh(ch)

    result = m.deliver_challan(ch.id, {}, _req(reason="delivered to customer"), db)
    db.refresh(ch)

    assert ch.status == m.ChallanStatus.DELIVERED
    assert ch.delivered_at is not None
