"""GST calculation on sales invoice creation.

Tests that create_invoice_from_challan and create_sales_invoice compute CGST/
SGST/IGST from product.gst_rate instead of hardcoding zero.

Run: python -m pytest backend/tests/test_invoice_gst.py -v
"""

import os
import sys
from types import SimpleNamespace
from decimal import Decimal

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

from backend.app import models  # noqa: E402
from backend.app.models import ChallanStatus  # noqa: E402
from backend.app.routes import sales as sales_routes  # noqa: E402

D = Decimal


def _req():
    return SimpleNamespace(headers={}, client=None)


def _customer(db):
    c = models.Customer(
        customer_id="C-GST", name="GST Test Customer", contact_number="9000000001"
    )
    db.add(c)
    db.commit()
    return c


def _product(db, product_id, name, gst_rate, base_rate_per_kg=100):
    p = models.Product(
        product_id=product_id,
        name=name,
        category_id=None,
        hsn_code="09103030",
        gst_rate=gst_rate,
        base_rate_per_kg=base_rate_per_kg,
    )
    db.add(p)
    db.commit()
    return p


def _packaging_size(db, product_id, size_name="500g", weight_in_kg=0.5, rate_per_kg=100):
    s = models.PackagingSize(
        product_id=product_id,
        size_name=size_name,
        weight_in_kg=weight_in_kg,
        rate_per_kg=rate_per_kg,
        packets_per_unit=1,
        threshold_packets=0,
        wrapper_weight_kg=0.008,
        wrapper_material_id=None,
        is_active=True,
    )
    db.add(s)
    db.commit()
    return s


def _create_confirmed_challan(db, customer, items_payload):
    """Create a challan and confirm it so invoice creation accepts it."""
    payload = {
        "customer_id": customer.id,
        "challan_date": "2026-10-15",
        "status": "DRAFT",
        "items": items_payload,
    }
    result = sales_routes.create_challan(payload, _req(), db)
    ch = (
        db.query(models.SalesChallan)
        .filter(models.SalesChallan.id == result["id"])
        .first()
    )
    ch.status = ChallanStatus.CONFIRMED
    db.commit()
    return ch


# ---------------------------------------------------------------------------
# RED: Invoice from challan - single GST rate
# ---------------------------------------------------------------------------


def test_invoice_from_challan_calculates_gst_single_rate(db):
    """5% GST on a 1150.00 line: taxable 1095.24, tax 54.76, CGST 27.38, SGST 27.38."""
    customer = _customer(db)
    p = _product(db, "P-GST-5", "Turmeric 5%", D("5"))
    s = _packaging_size(db, p.id)

    ch = _create_confirmed_challan(
        db,
        customer,
        [
            {
                "product_id": p.id,
                "packaging_size_id": s.id,
                "quantity": 10,
                "weight": 5,
                "rate_per_kg": 230,
                "amount": 1150,
            }
        ],
    )

    inv = sales_routes.create_invoice_from_challan(ch.id, _req(), db)

    # create_invoice_from_challan returns a dict; re-fetch the SalesInvoice ORM object.
    inv_obj = db.query(models.SalesInvoice).filter(
        models.SalesInvoice.challan_id == ch.id
    ).first()

    assert inv_obj.cgst == D("27.38"), f"expected CGST 27.38, got {inv_obj.cgst}"
    assert inv_obj.sgst == D("27.38"), f"expected SGST 27.38, got {inv_obj.sgst}"
    assert inv_obj.igst == D("0"), f"expected IGST 0, got {inv_obj.igst}"
    assert inv_obj.total_tax == D("54.76"), f"expected total_tax 54.76, got {inv_obj.total_tax}"
    assert inv_obj.taxable_value == D("1095.24"), f"expected taxable 1095.24, got {inv_obj.taxable_value}"
    assert inv_obj.grand_total == D("1150.00"), f"expected grand_total 1150.00, got {inv_obj.grand_total}"
    assert inv_obj.intra_state is True


def test_invoice_from_challan_calculates_gst_multiple_rates(db):
    """Mixed 5% and 12% lines: totals must be sums of per-line extraction."""
    customer = _customer(db)
    p5 = _product(db, "P-GST-5A", "Turmeric 5%", D("5"))
    p12 = _product(db, "P-GST-12", "Coriander 12%", D("12"))
    s5 = _packaging_size(db, p5.id)
    s12 = _packaging_size(db, p12.id)

    ch = _create_confirmed_challan(
        db,
        customer,
        [
            {
                "product_id": p5.id,
                "packaging_size_id": s5.id,
                "quantity": 10,
                "weight": 5,
                "rate_per_kg": 230,
                "amount": 1150,
            },
            {
                "product_id": p12.id,
                "packaging_size_id": s12.id,
                "quantity": 5,
                "weight": 5,
                "rate_per_kg": 224,
                "amount": 1120,
            },
        ],
    )

    inv = sales_routes.create_invoice_from_challan(ch.id, _req(), db)

    inv_obj = db.query(models.SalesInvoice).filter(
        models.SalesInvoice.challan_id == ch.id
    ).first()

    # Line 1: 1150 @ 5% -> taxable 1095.24, tax 54.76
    # Line 2: 1120 @ 12% -> taxable 1000.00, tax 120.00
    assert inv_obj.taxable_value == D("2095.24"), f"expected 2095.24, got {inv_obj.taxable_value}"
    assert inv_obj.total_tax == D("174.76"), f"expected 174.76, got {inv_obj.total_tax}"
    assert inv_obj.cgst == D("87.38"), f"expected CGST 87.38, got {inv_obj.cgst}"
    assert inv_obj.sgst == D("87.38"), f"expected SGST 87.38, got {inv_obj.sgst}"
    assert inv_obj.igst == D("0"), f"expected IGST 0, got {inv_obj.igst}"
    assert inv_obj.grand_total == D("2270.00"), f"expected 2270.00, got {inv_obj.grand_total}"


def test_invoice_item_has_gst_fields_populated(db):
    """Each SalesInvoiceItem must carry gst_rate, cgst, sgst, igst from the line."""
    customer = _customer(db)
    p = _product(db, "P-GST-ITEM", "Item GST", D("18"))
    s = _packaging_size(db, p.id, rate_per_kg=300)

    ch = _create_confirmed_challan(
        db,
        customer,
        [
            {
                "product_id": p.id,
                "packaging_size_id": s.id,
                "quantity": 2,
                "weight": 2,
                "rate_per_kg": 590,
                "amount": 1180,
            }
        ],
    )

    inv = sales_routes.create_invoice_from_challan(ch.id, _req(), db)

    inv_obj = db.query(models.SalesInvoice).filter(
        models.SalesInvoice.challan_id == ch.id
    ).first()

    item = db.query(models.SalesInvoiceItem).filter(
        models.SalesInvoiceItem.invoice_id == inv_obj.id
    ).first()
    assert item is not None, "no invoice item found"
    assert item.gst_rate == D("18"), f"expected gst_rate 18, got {item.gst_rate}"
    # 1180 @ 18% -> taxable 1000.00, tax 180.00, CGST 90.00, SGST 90.00
    assert item.taxable_value == D("1000.00"), f"expected 1000.00, got {item.taxable_value}"
    assert item.cgst == D("90.00"), f"expected CGST 90.00, got {item.cgst}"
    assert item.sgst == D("90.00"), f"expected SGST 90.00, got {item.sgst}"
    assert item.igst == D("0"), f"expected IGST 0, got {item.igst}"


# ---------------------------------------------------------------------------
# RED: create_sales_invoice (payload route) also calculates GST
# ---------------------------------------------------------------------------


def test_create_sales_invoice_payload_calculates_gst(db):
    """create_sales_invoice(payload) must compute GST, not hardcode zero."""
    customer = _customer(db)
    p = _product(db, "P-GST-PAY", "Payload GST", D("5"))
    s = _packaging_size(db, p.id)

    ch = _create_confirmed_challan(
        db,
        customer,
        [
            {
                "product_id": p.id,
                "packaging_size_id": s.id,
                "quantity": 10,
                "weight": 5,
                "rate_per_kg": 230,
                "amount": 1150,
            }
        ],
    )

    inv = sales_routes.create_sales_invoice({"challan_id": ch.id}, _req(), db)

    assert inv.cgst == D("27.38"), f"expected CGST 27.38, got {inv.cgst}"
    assert inv.sgst == D("27.38"), f"expected SGST 27.38, got {inv.sgst}"
    assert inv.total_tax == D("54.76"), f"expected total_tax 54.76, got {inv.total_tax}"
    assert inv.grand_total == D("1150.00"), f"expected grand_total 1150.00, got {inv.grand_total}"


# ---------------------------------------------------------------------------
# RED: Unconfigured GST rate (0) must refuse invoicing
# ---------------------------------------------------------------------------


def test_invoice_refuses_when_product_gst_rate_is_zero(db):
    """A product with gst_rate=0 must not be invoiced (guessed 0% is wrong)."""
    customer = _customer(db)
    p = _product(db, "P-GST-ZERO", "No GST", D("0"))
    s = _packaging_size(db, p.id)

    ch = _create_confirmed_challan(
        db,
        customer,
        [
            {
                "product_id": p.id,
                "packaging_size_id": s.id,
                "quantity": 10,
                "weight": 5,
                "rate_per_kg": 200,
                "amount": 1000,
            }
        ],
    )

    try:
        sales_routes.create_invoice_from_challan(ch.id, _req(), db)
    except Exception as e:
        # Any exception is acceptable here; the key is that it does not silently
        # produce a zero-GST invoice.
        return
    raise AssertionError("invoicing a zero-GST-rate product should refuse, not succeed")
