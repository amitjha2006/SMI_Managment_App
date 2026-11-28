"""Transport/other charges on purchase invoices: proportional allocation.

The merchant's real cost per kg is purchase rate + GST + its share of the
invoice's transport and other charges. Charges are split across line items
pro-rata to each line's kg and shown per kg and as a landed total-cost
column. They only inform costing: the invoice payable total (what the
supplier is owed, what supplier payments settle) keeps excluding them,
and the total stays overridable to follow the paper invoice.

Run: python -m pytest backend/tests/test_purchase_invoice_charges.py -v
"""

import os
import sys
from decimal import Decimal
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

import backend.main as m  # noqa: E402
from backend.app import models  # noqa: E402
from backend.app.routes.purchase import list_purchase_invoices  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None)


def _supplier(db):
    s = models.Supplier(supplier_id="S-CHG", name="Charge Supplier", contact_number="9000000001")
    db.add(s)
    db.commit()
    return s


def _material(db, code, name):
    mat = models.RawMaterial(material_id=code, name=name, unit="kg", current_stock=Decimal("0"))
    db.add(mat)
    db.commit()
    return mat


def _create(db, items, transport="150", other="300", paid="0", total_amount=None):
    payload = {
        "supplier_id": _supplier(db).id,
        "invoice_date": "2026-10-15T10:00:00",
        "transport_charges": transport,
        "other_charges": other,
        "paid_amount": paid,
        "items": items,
    }
    if total_amount is not None:
        payload["total_amount"] = total_amount
    return m.create_purchase_invoice(payload, _req(), db)


def _two_line_payload(db):
    a = _material(db, "RM-CA", "Charge Seed (Large)")
    b = _material(db, "RM-CB", "Charge Seed (Small)")
    return [
        {"raw_material_id": a.id, "quantity": 100, "rate": 10, "gst_percent": 0},
        {"raw_material_id": b.id, "quantity": 50, "rate": 20, "gst_percent": 0},
    ]


def test_charges_allocate_pro_rata_to_kg(db):
    """100 kg + 50 kg: each charge splits 2/3 and 1/3 â†’ both lines see the
    same per-kg share (1/kg transport, 2/kg other) for 150/300 totals."""
    items = _two_line_payload(db)
    data = _create(db, items)
    it_a, it_b = data["items"]
    assert Decimal(str(it_a["transport_amount"])) == Decimal("100")
    assert Decimal(str(it_a["other_amount"])) == Decimal("200")
    assert Decimal(str(it_b["transport_amount"])) == Decimal("50")
    assert Decimal(str(it_b["other_amount"])) == Decimal("100")


def test_per_kg_cost_includes_gst_and_charges(db):
    items = _two_line_payload(db)
    data = _create(db, items)
    # The create response already carries display dicts with the computed
    # per-kg fields (no second helper round-trip needed).
    d_a, d_b = data["items"]
    # A: 10 + 1.0 transport + 2.0 other = 13; B: 20 + 1.0 + 2.0 = 23.
    assert Decimal(str(d_a["total_cost_per_kg"])) == Decimal("13")
    assert Decimal(str(d_b["total_cost_per_kg"])) == Decimal("23")


def test_payable_total_excludes_charges(db):
    """Goods value only: 100Ã—10 + 50Ã—20 = 2000. Transport is not part of
    what the supplier is owed, so outstanding = total âˆ’ payments."""
    items = _two_line_payload(db)
    data = _create(db, items, paid="500")
    assert Decimal(str(data["total_amount"])) == Decimal("2000")
    assert Decimal(str(data["outstanding_amount"])) == Decimal("1500")
    assert Decimal(str(data["transport_charges"])) == Decimal("150")
    assert Decimal(str(data["other_charges"])) == Decimal("300")


def test_editable_total_follows_the_paper_invoice(db):
    """A typed total wins over the computed one (dues key off it)."""
    items = _two_line_payload(db)
    data = _create(db, items, total_amount="1950")
    assert Decimal(str(data["total_amount"])) == Decimal("1950")
    assert Decimal(str(data["outstanding_amount"])) == Decimal("1950")


def test_per_kg_cost_with_gst_only(db):
    """No charges at all: landed cost is just GST-inclusive rate."""
    a = _material(db, "RM-CG", "Charge GST Seed")
    data = _create(
        db,
        [{"raw_material_id": a.id, "quantity": 100, "rate": 10, "gst_percent": 10}],
        transport="0",
        other="0",
    )
    it = data["items"][0]
    assert Decimal(str(it["amount"])) == Decimal("1100")
    # The create response is already the display dict with the per-kg math.
    assert Decimal(str(it["total_cost_per_kg"])) == Decimal("11")


def test_negative_transport_refused(db):
    items = _two_line_payload(db)
    with pytest.raises(HTTPException) as err:
        _create(db, items, transport="-5")
    assert err.value.status_code == 400
    db.rollback()


def test_detail_view_shows_cost_columns():
    """The saved-invoice detail table carries the per-kg cost columns."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(root, "frontend", "pages", "invoices.html"), encoding="utf-8") as fh:
        html = fh.read()
    i = html.find("window.viewInvoice")
    assert i >= 0
    body = html[i: i + 3000]
    assert "total_cost_per_kg" in body, "detail view missing Total Cost/kg column"


# --- BUG-014: manual invoice number + paid_amount / outstanding --------------


def test_manual_invoice_number_is_used_not_auto_generated(db):
    """When the operator types an invoice number, it must be saved as-is
    instead of being replaced by an auto-generated number."""
    items = _two_line_payload(db)
    payload = {
        "supplier_id": _supplier(db).id,
        "invoice_date": "2026-10-15T10:00:00",
        "invoice_number": "MANUAL-2026-001",
        "transport_charges": "0",
        "other_charges": "0",
        "items": items,
    }
    data = m.create_purchase_invoice(payload, _req(), db)
    assert data["invoice_number"] == "MANUAL-2026-001", (
        f"expected manual number MANUAL-2026-001, got {data['invoice_number']!r}"
    )


def test_paid_amount_reduces_outstanding_on_schema_path(db):
    """When paid_amount is sent via the schema (HTTP) path, outstanding must be
    total - paid, not just total."""
    from backend.app.schemas import PurchaseInvoiceCreate, PurchaseInvoiceItemCreate

    items = _two_line_payload(db)
    invoice = PurchaseInvoiceCreate(
        supplier_id=_supplier(db).id,
        invoice_date=__import__("datetime").datetime(2026, 10, 15, 10, 0, 0),
        invoice_number="PAID-2026-002",
        paid_amount=Decimal("500"),
        items=[
            PurchaseInvoiceItemCreate(**{**it, "amount": Decimal(str(it["quantity"] * it["rate"]))})
            for it in items
        ],
        transport_charges=Decimal("0"),
        other_charges=Decimal("0"),
    )
    data = m.create_purchase_invoice(invoice, _req(), db)
    assert Decimal(str(data["outstanding_amount"])) == Decimal("1500"), (
        f"expected outstanding 1500 (2000 total - 500 paid), got {data['outstanding_amount']!r}"
    )


# --- BUG-016: schema path computes line-item amount from qty/rate/gst ---------


def test_schema_path_computes_amount_from_qty_rate_gst(db):
    """Frontend sends qty/rate/gst_percent but not amount; backend must compute it
    from qty*rate*(1+gst/100) so Total/Outstanding reflect the line items."""
    from backend.app.schemas import PurchaseInvoiceCreate, PurchaseInvoiceItemCreate

    items = _two_line_payload(db)  # no 'amount' field — as the frontend sends
    invoice = PurchaseInvoiceCreate(
        supplier_id=_supplier(db).id,
        invoice_date=__import__("datetime").datetime(2026, 10, 15, 10, 0, 0),
        invoice_number="COMPUTE-2026-003",
        paid_amount=Decimal("0"),
        items=[PurchaseInvoiceItemCreate(**it) for it in items],
        transport_charges=Decimal("0"),
        other_charges=Decimal("0"),
    )
    data = m.create_purchase_invoice(invoice, _req(), db)
    # Item A: 100 kg x ₹10 x 1.00 = ₹1000; Item B: 50 kg x ₹20 x 1.00 = ₹1000
    assert Decimal(str(data["total_amount"])) == Decimal("2000"), (
        f"expected total 2000, got {data['total_amount']!r}"
    )
    assert Decimal(str(data["outstanding_amount"])) == Decimal("2000"), (
        f"expected outstanding 2000, got {data['outstanding_amount']!r}"
    )
    it_a, it_b = data["items"]
    assert Decimal(str(it_a["amount"])) == Decimal("1000"), (
        f"item A amount should be 1000, got {it_a['amount']!r}"
    )
    assert Decimal(str(it_b["amount"])) == Decimal("1000"), (
        f"item B amount should be 1000, got {it_b['amount']!r}"
    )


# --- BUG-015: Show Archive on purchase invoice list ---------------------------


def test_list_excludes_archived_by_default(db):
    """Archived purchase invoices must not show in the default list."""
    items = _two_line_payload(db)
    data = _create(db, items)
    inv_id = data["id"]
    inv = db.query(models.PurchaseInvoice).filter(models.PurchaseInvoice.id == inv_id).first()
    inv.is_archived = True
    db.commit()

    # Default list (include_archived=False) must exclude it.
    rows = list_purchase_invoices(db=db)
    assert not any(r.id == inv_id for r in rows), "archived invoice should not appear by default"

    # With include_archived=True it must appear.
    rows = list_purchase_invoices(include_archived=True, db=db)
    assert any(r.id == inv_id for r in rows), "archived invoice should appear when include_archived=True"


# --- BUG-016: purchase invoice confirms on creation so stock posts -----------


def test_purchase_invoice_confirmed_on_creation_posts_stock(db):
    """New purchase invoice must be auto-confirmed so _post_purchase_movement
    advances raw-material stock and creates a movement ledger row."""
    items = _two_line_payload(db)
    data = _create(db, items)
    inv_id = data["id"]
    inv = db.query(models.PurchaseInvoice).filter(models.PurchaseInvoice.id == inv_id).first()
    assert inv.is_confirmed is True, "new purchase invoice should be confirmed on creation"

    # Raw material stock should have advanced by the item quantities.
    mat_a = db.query(models.RawMaterial).filter(
        models.RawMaterial.id == items[0]["raw_material_id"]
    ).first()
    mat_b = db.query(models.RawMaterial).filter(
        models.RawMaterial.id == items[1]["raw_material_id"]
    ).first()
    assert Decimal(str(mat_a.current_stock)) == Decimal("100"), (
        f"material A stock should be 100, got {mat_a.current_stock!r}"
    )
    assert Decimal(str(mat_b.current_stock)) == Decimal("50"), (
        f"material B stock should be 50, got {mat_b.current_stock!r}"
    )

    # Movement ledger rows should exist.
    moves = db.query(models.RawMaterialStockMovement).filter(
        models.RawMaterialStockMovement.reference_id == inv_id
    ).all()
    assert len(moves) == 2, f"expected 2 stock movements, got {len(moves)}"


# --- BUG-018: supplier payment creation rejects input without id ----------


def test_create_supplier_payment_accepts_create_schema(db):
    """create_supplier_payment must accept SupplierPaymentCreate (no id
    required), not SupplierPaymentSchema (id required). The frontend sends
    payment data without an id field."""
    from backend.app.schemas import SupplierPaymentCreate

    items = _two_line_payload(db)
    data = _create(db, items)
    inv_id = data["id"]

    payment = SupplierPaymentCreate(
        purchase_invoice_id=inv_id,
        payment_date=__import__("datetime").datetime(2026, 10, 15, 11, 0, 0),
        amount=Decimal("500"),
        payment_mode="upi",
    )
    result = m.create_supplier_payment(payment, _req(), db)
    assert result.amount == Decimal("500"), f"expected amount 500, got {result.amount!r}"
    assert result.payment_mode == "upi"
    assert result.purchase_invoice_id == inv_id


# --- BUG-019: supplier payment reduces outstanding on invoice ----------------


def test_supplier_payment_reduces_outstanding(db):
    """Creating a supplier payment must reduce the invoice's paid_amount /
    outstanding_amount and update payment_status."""
    from backend.app.schemas import SupplierPaymentCreate

    items = _two_line_payload(db)
    data = _create(db, items)
    inv_id = data["id"]
    inv = db.query(models.PurchaseInvoice).filter(models.PurchaseInvoice.id == inv_id).first()
    assert Decimal(str(inv.outstanding_amount)) == Decimal("2000")

    payment = SupplierPaymentCreate(
        purchase_invoice_id=inv_id,
        payment_date=__import__("datetime").datetime(2026, 10, 15, 11, 0, 0),
        amount=Decimal("500"),
        payment_mode="upi",
    )
    result = m.create_supplier_payment(payment, _req(), db)

    # Invoice must be refreshed to see the updates.
    db.refresh(inv)
    assert Decimal(str(inv.paid_amount)) == Decimal("500"), (
        f"expected paid_amount 500, got {inv.paid_amount!r}"
    )
    assert Decimal(str(inv.outstanding_amount)) == Decimal("1500"), (
        f"expected outstanding 1500 (2000 - 500), got {inv.outstanding_amount!r}"
    )
    assert inv.payment_status.value == "partial", (
        f"expected payment_status partial, got {inv.payment_status.value!r}"
    )


# --- BUG-020: supplier payment archive/restore reverts invoice balance -------


def test_supplier_payment_archive_reverts_invoice_balance(db):
    """Archiving a supplier payment must subtract its amount from the invoice's
    paid_amount and add it back to outstanding_amount."""
    from backend.app.schemas import SupplierPaymentCreate
    from types import SimpleNamespace

    items = _two_line_payload(db)
    data = _create(db, items)
    inv_id = data["id"]

    payment = SupplierPaymentCreate(
        purchase_invoice_id=inv_id,
        payment_date=__import__("datetime").datetime(2026, 10, 15, 11, 0, 0),
        amount=Decimal("500"),
        payment_mode="upi",
    )
    m.create_supplier_payment(payment, _req(), db)
    pay = db.query(models.SupplierPayment).filter(
        models.SupplierPayment.purchase_invoice_id == inv_id
    ).first()

    req = SimpleNamespace(query_params={"reason": "duplicate entry"}, headers={}, client=None)
    result = m.archive_supplier_payment(pay.id, req, db)
    assert result["status"] == "archived"

    inv = db.query(models.PurchaseInvoice).filter(models.PurchaseInvoice.id == inv_id).first()
    assert Decimal(str(inv.paid_amount)) == Decimal("0"), (
        f"expected paid_amount 0 after archive, got {inv.paid_amount!r}"
    )
    assert Decimal(str(inv.outstanding_amount)) == Decimal("2000"), (
        f"expected outstanding 2000 after archive, got {inv.outstanding_amount!r}"
    )


def test_supplier_payment_restore_readds_invoice_balance(db):
    """Restoring a supplier payment must add its amount back to the invoice's
    paid_amount and subtract it from outstanding_amount."""
    from backend.app.schemas import SupplierPaymentCreate
    from types import SimpleNamespace

    items = _two_line_payload(db)
    data = _create(db, items)
    inv_id = data["id"]

    payment = SupplierPaymentCreate(
        purchase_invoice_id=inv_id,
        payment_date=__import__("datetime").datetime(2026, 10, 15, 11, 0, 0),
        amount=Decimal("500"),
        payment_mode="upi",
    )
    m.create_supplier_payment(payment, _req(), db)
    pay = db.query(models.SupplierPayment).filter(
        models.SupplierPayment.purchase_invoice_id == inv_id
    ).first()

    req = SimpleNamespace(query_params={"reason": "duplicate entry"}, headers={}, client=None)
    m.archive_supplier_payment(pay.id, req, db)
    result = m.restore_supplier_payment(pay.id, req, db)
    assert result["status"] == "restored"

    inv = db.query(models.PurchaseInvoice).filter(models.PurchaseInvoice.id == inv_id).first()
    assert Decimal(str(inv.paid_amount)) == Decimal("500"), (
        f"expected paid_amount 500 after restore, got {inv.paid_amount!r}"
    )
    assert Decimal(str(inv.outstanding_amount)) == Decimal("1500"), (
        f"expected outstanding 1500 after restore, got {inv.outstanding_amount!r}"
    )


# --- BUG-021: payment archive/restore frontend sends reason --------------


def test_delete_invoice_payment_sends_reason():
    """Frontend archive must prompt for reason and send ?reason= so
    _change_reason (money endpoint) doesn't return 400."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(root, "frontend", "pages", "invoices.html"), encoding="utf-8") as fh:
        html = fh.read()
    i = html.find("window.deleteInvoicePayment = async function")
    assert i >= 0, "deleteInvoicePayment not found"
    body = html[i: i + 700]
    assert "prompt(" in body, "archive does not prompt for reason"
    assert '?reason="' in body or "?reason=" in body, "archive does not send ?reason= query param"


def test_restore_invoice_payment_sends_reason():
    """Frontend restore must prompt for reason and send ?reason= so
    _change_reason (money endpoint) doesn't return 400."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(root, "frontend", "pages", "invoices.html"), encoding="utf-8") as fh:
        html = fh.read()
    i = html.find("window.restoreInvoicePayment = async function")
    assert i >= 0, "restoreInvoicePayment not found"
    body = html[i: i + 700]
    assert "prompt(" in body, "restore does not prompt for reason"
    assert '?reason="' in body or "?reason=" in body, "restore does not send ?reason= query param"


# --- BUG-023: purchase invoice transport/other charges create expense entries


def test_purchase_invoice_charges_create_expense_entries(db):
    """Transport and other charges on a purchase invoice must create Expense
    entries so they appear in the expense list."""
    from backend.app import models

    items = _two_line_payload(db)
    data = _create(db, items, transport="500", other="300")
    inv_id = data["id"]

    # Transport expense entry must exist
    transport_exp = db.query(models.Expense).filter(
        models.Expense.description.contains("Transport")
    ).first()
    assert transport_exp is not None, "transport expense entry not created"
    assert Decimal(str(transport_exp.amount)) == Decimal("500"), (
        f"transport expense amount should be 500, got {transport_exp.amount!r}"
    )

    # Other charges expense entry must exist
    other_exp = db.query(models.Expense).filter(
        models.Expense.description.contains("Other Charges")
    ).first()
    assert other_exp is not None, "other charges expense entry not created"
    assert Decimal(str(other_exp.amount)) == Decimal("300"), (
        f"other charges expense amount should be 300, got {other_exp.amount!r}"
    )


# --- BUG-024: expense category_name returns object instead of string --------


def test_expense_category_name_returns_string(db):
    """list_expenses must return category_name as a string (the category name),
    not an ORM object which serializes to '[object Object]' in JSON."""
    from backend.app import models
    from backend.app.routes.reports import list_expenses

    cat = models.ExpenseCategory(name="Transport")
    db.add(cat)
    db.commit()
    exp = models.Expense(
        category_id=cat.id,
        description="Freight",
        amount=Decimal("100"),
        date=__import__("datetime").date(2026, 11, 28),
        payment_mode="cash",
        payee="Supplier",
    )
    db.add(exp)
    db.commit()

    rows = list_expenses(db=db)
    assert rows, "no expenses returned"
    row = rows[0]
    assert isinstance(row["category_name"], str), (
        f"category_name should be a string, got {type(row['category_name']).__name__}: {row['category_name']!r}"
    )
    assert row["category_name"] == "Transport", (
        f"category_name should be 'Transport', got {row['category_name']!r}"
    )


# --- BUG-025: duplicate invoice number returns proper error --------


def test_duplicate_invoice_number_returns_proper_error(db):
    """Creating a purchase invoice with a duplicate invoice number must return
    a clear HTTP error (not a raw 500 with garbage JSON)."""
    from backend.app import models
    from types import SimpleNamespace

    # Create a unique supplier for this test
    sup = models.Supplier(
        supplier_id="S-DUP", name="Dup Supplier", contact_number="9000000002"
    )
    db.add(sup)
    db.commit()

    items = _two_line_payload(db)
    payload1 = {
        "supplier_id": sup.id,
        "invoice_date": "2026-10-15T10:00:00",
        "invoice_number": "DUP-001",
        "transport_charges": "0",
        "other_charges": "0",
        "items": items,
    }
    m.create_purchase_invoice(payload1, _req(), db)

    # Same invoice number again -> should get a clear error, not IntegrityError 500
    payload2 = {
        "supplier_id": sup.id,
        "invoice_date": "2026-10-15T11:00:00",
        "invoice_number": "DUP-001",
        "transport_charges": "0",
        "other_charges": "0",
        "items": items,
    }
    with pytest.raises(HTTPException) as err:
        m.create_purchase_invoice(payload2, _req(), db)
    assert err.value.status_code in (400, 409), (
        f"expected HTTP 400/409 for duplicate invoice number, got {err.value.status_code}"
    )
    assert "already exists" in str(err.value.detail).lower(), (
        f"error detail should mention duplicate, got: {err.value.detail!r}"
    )
    db.rollback()


# --- BUG-026: duplicate material_id on raw material returns proper error ------


def test_duplicate_raw_material_id_returns_proper_error(db):
    """Creating a raw material with a duplicate material_id must return a clear
    HTTP error (not a raw 500 with garbage JSON)."""
    from backend.app import models
    from backend.app.routes.raw_materials import create_raw_material
    from backend.app.schemas import RawMaterialCreate
    from types import SimpleNamespace

    cat = models.RawMaterialCategory(name="RM-CAT-DUP")
    db.add(cat)
    db.commit()

    mat1 = models.RawMaterial(
        material_id="RM-DUP", name="Dup Material", unit="kg", current_stock=0,
        category_id=cat.id,
    )
    db.add(mat1)
    db.commit()

    # Creating another raw material with the same material_id should fail.
    payload = RawMaterialCreate(
        material_id="RM-DUP", name="Dup Material 2", unit="kg",
        category_id=cat.id,
    )
    req = SimpleNamespace(headers={}, client=None)
    with pytest.raises(HTTPException) as err:
        create_raw_material(payload, req, db)
    assert err.value.status_code in (400, 409), (
        f"expected HTTP 400/409 for duplicate material_id, got {err.value.status_code}"
    )
    assert "already exists" in str(err.value.detail).lower(), (
        f"error detail should mention duplicate, got: {err.value.detail!r}"
    )
