"""Sales challan, finished stock, stock adjustments, analysis routes"""
import re
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, false
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, date
from decimal import Decimal as D

from backend.app.core.database import get_db
from backend.app.models import (
    Customer,
    CustomerPayment,
    Employee,
    Expense,
    ExpenseCategory,
    FinishedProductStockMovement,
    PackagingSize,
    Product,
    PrintFooter,
    ProductionEntry,
    PurchaseInvoice,
    RawMaterial,
    RawMaterialStockMovement,
    ReturnStatus,
    SalesChallan,
    SalesChallanItem,
    SalesInvoice,
    SalesInvoiceItem,
    SalesReturn,
    SalesReturnItem,
    Supplier,
    SupplierPayment,
)
from backend.app.models.finished_product import FinishedProductMovementType
from backend.app.schemas import (
    SalesChallanCreate,
    SalesChallanSchema,
    ChallanStatus,
    SalesInvoiceSchema,
    CustomerPaymentSchema,
    SalesReturnCreate,
    SalesReturnSchema,
    SalesReturnItemCreate,
    SalesReturnItemSchema,
)
from backend.app.core.shared import (
    _audit,
    _change_reason,
    _current_user,
    _reject_if_archived,
    _archive_record,
    _restore_record,
    _ist_wall,
    _request_payload,
    _request_user_and_role,
)
from backend.app.services import challan_snapshot as _snap
from backend.app.services import gst
from backend.app.services.amount_in_words import amount_in_words
from backend.app.services.pdf_export import render_invoice_pdf
from backend.app.services.stock_posting import challan_stock_posted, post_challan_sales_movements, post_challan_return_movements, return_stock_posted

router = APIRouter()


@router.get("/challans/dispatch-options")
def challan_dispatch_options(db: Session = Depends(get_db)):
    """Distinct transporters and vehicles from recent challans for datalists.

    Most-recent-first, case-insensitive dedup (latest casing wins), blanks
    and nulls dropped. Frontend fills <datalist> options from these.
    """
    rows = (
        db.query(SalesChallan.transporter, SalesChallan.vehicle_no, SalesChallan.challan_date)
        .filter(
            SalesChallan.is_archived == False,  # noqa: E712
            SalesChallan.challan_date.isnot(None),
        )
        .order_by(SalesChallan.challan_date.desc(), SalesChallan.id.desc())
        .all()
    )
    transporters, vehicles = [], []
    seen_t, seen_v = set(), set()
    for transporter, vehicle, _date in rows:
        if transporter and isinstance(transporter, str):
            key = transporter.strip().lower()
            if key and key not in seen_t:
                seen_t.add(key)
                transporters.append(transporter.strip())
        if vehicle and isinstance(vehicle, str):
            key = vehicle.strip().lower()
            if key and key not in seen_v:
                seen_v.add(key)
                vehicles.append(vehicle.strip())
    return {"transporters": transporters, "vehicles": vehicles}


# Challan routes
class _ChallanRow(dict):
    """dict subclass that also exposes keys as attributes, so both
    r["challan_number"] and r.challan_number work."""
    def __init__(self, **kwargs):
        super().__init__(kwargs)

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")


@router.get("/challans", response_model=list[SalesChallanSchema])
def list_challans(request: Request = None, include_archived: bool = False, db: Session = Depends(get_db)):
    from backend.app.core.shared import _challan_entry_allowed, _current_user, _latest_login_at
    user = _current_user(db, request) if request else None
    query = db.query(SalesChallan).order_by(SalesChallan.id.desc())  # noqa: E712
    if not include_archived:
        query = query.filter(SalesChallan.is_archived == False)  # noqa: E712
    if user and hasattr(user, 'role'):
        from backend.app.models.user import UserRole
        if user.role == UserRole.CHALLAN_ENTRY:
            # Get latest login for this user
            login_at = _latest_login_at(db, user.id)
            if login_at:
                from datetime import datetime
                query = query.filter(SalesChallan.challan_date >= login_at.date())
    result = []
    # Query confirmed returns explicitly (lazy loading c.returns can return
    # empty after other DB operations in the same request). Group by challan_id.
    confirmed_returns = {}
    for r in db.query(SalesReturn).filter(
        SalesReturn.status == ReturnStatus.CONFIRMED,
    ).all():
        confirmed_returns.setdefault(r.challan_id, D("0"))
        confirmed_returns[r.challan_id] += _ch_dec(r.qty_returned)
    for c in query.all():
        total_qty = D("0")
        for it in c.items:
            total_qty += _ch_dec(it.quantity)
        returned_qty = confirmed_returns.get(c.id, D("0"))
        result.append(_ChallanRow(
            id=c.id,
            challan_number=c.challan_number,
            challan_date=c.challan_date.isoformat() if c.challan_date else None,
            customer_id=c.customer_id,
            customer_name=c.customer.name if c.customer else "",
            status=c.status.value if c.status else None,
            total_price=float(c.total_price or 0),
            paid_amount=float(c.paid_amount or 0),
            outstanding_amount=float(c.outstanding_amount or 0),
            total_weight=float(c.total_weight or 0),
            total_qty=float(total_qty),
            returned_qty=float(returned_qty),
            dispatched_at=c.dispatched_at.isoformat() if c.dispatched_at else None,
            delivered_at=c.delivered_at.isoformat() if c.delivered_at else None,
            items=[],
            created_at=c.created_at.isoformat() if c.created_at else None,
            is_archived=c.is_archived,
        ))
    return result


@router.get("/challans/{challan_id}")
def get_challan(challan_id: int, db: Session = Depends(get_db)):
    row = (
        db.query(SalesChallan, Customer)
        .join(Customer, SalesChallan.customer_id == Customer.id)
        .filter(SalesChallan.id == challan_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Challan not found")
    c, cust = row
    # Query items fresh from DB to avoid SQLAlchemy session expiry after commit
    items_data = (
        db.query(SalesChallanItem)
        .filter(SalesChallanItem.challan_id == c.id)
        .order_by(SalesChallanItem.id)
        .all()
    )
    # Query returns explicitly — lazy loading on c.returns can return empty
    # after other DB operations in the same request. Confirmed returns only.
    returns = (
        db.query(SalesReturn)
        .filter(SalesReturn.challan_id == c.id)
        .order_by(SalesReturn.id.desc())
        .all()
    )
    # Fetch selected footer template body if set (per-challan footer override)
    footer_body = ""
    if c.footer_id:
        footer = db.query(PrintFooter).filter(PrintFooter.id == c.footer_id).first()
        if footer:
            footer_body = footer.body or ""
    # Fall back to current company profile for old challans created before
    # company details were set — same fallback invoices use in _invoice_to_dict.
    from backend.app.services.challan_snapshot import company_profile as _cp
    company = _cp(db)
    return {
        "id": c.id,
        "challan_number": c.challan_number,
        "challan_date": c.challan_date.isoformat() if c.challan_date else None,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "customer_id": c.customer_id,
        "customer_name": cust.name,
        "status": c.status.value if c.status else "",
        "total_weight": float(c.total_weight or 0),
        "total_price": float(c.total_price or 0),
        "paid_amount": float(c.paid_amount or 0),
        "outstanding_amount": float(c.outstanding_amount or 0),
        "total_qty": float(sum((_ch_dec(it.quantity) for it in items_data), D("0"))),
        "returned_qty": float(sum((_ch_dec(r.qty_returned) for r in returns if r.status == ReturnStatus.CONFIRMED), D("0"))),
        "notes": c.notes,
        "dispatched_at": c.dispatched_at.isoformat() if c.dispatched_at else None,
        "delivered_at": c.delivered_at.isoformat() if c.delivered_at else None,
        "transporter": c.transporter or "",
        "vehicle_no": c.vehicle_no or "",
        "company_name": c.company_name or company.get("name", ""),
        "company_address": c.company_address or company.get("address", ""),
        "company_gstin": c.company_gstin or company.get("gstin", ""),
        "company_phone": c.company_phone or company.get("phone", ""),
        "company_email": c.company_email or company.get("email", ""),
        "company_terms": c.company_terms or company.get("terms", ""),
        "cust_company_name": c.cust_company_name or "",
        "cust_address": c.cust_address or "",
        "cust_gst_no": c.cust_gst_no or "",
        "cust_contact_number": c.cust_contact_number or "",
        "company_snapshot_at": c.company_snapshot_at.isoformat() if c.company_snapshot_at else None,
        "footer_id": c.footer_id,
        "footer_body": footer_body,
        "is_archived": c.is_archived,
        "archived_at": c.archived_at.isoformat() if c.archived_at else None,
        "archived_by": c.archived_by,
        "items": [
            {
                "id": it.id,
                "challan_id": it.challan_id,
                "product_id": it.product_id,
                "packaging_size_id": it.packaging_size_id,
                "quantity": float(it.quantity or 0),
                "weight": float(it.weight or 0),
                "rate_per_kg": float(it.rate_per_kg or 0),
                "amount": float(it.amount or 0),
                "product_name": it.product_name or "",
                "size_name": it.size_name or "",
                "hsn_code": it.hsn_code or "",
            }
            for it in items_data
        ],
        # Return entries against this challan — newest first, confirmed only
        "returns": [
            {
                "id": r.id,
                "return_date": r.return_date.isoformat() if r.return_date else None,
                "qty_returned": float(r.qty_returned or 0),
                "weight_returned": float(r.weight_returned or 0),
                "amount_returned": float(r.amount_returned or 0),
                "reason": r.reason or "",
                "status": r.status.value,
                "items": [
                    {
                        "product_id": ri.product_id,
                        "product_name": ri.product_name or "",
                        "size_name": ri.size_name or "",
                        "quantity": float(ri.quantity or 0),
                        "weight": float(ri.weight or 0),
                        "rate_per_kg": float(ri.rate_per_kg or 0),
                        "amount": float(ri.amount or 0),
                    }
                    for ri in (r.items or [])
                ],
            }
            for r in returns
            if r.status == ReturnStatus.CONFIRMED
        ],
        "total_in_words": amount_in_words(c.total_price or 0),
    }


@router.get("/challans/{challan_id}/invoice")
def get_challan_invoice(challan_id: int, db: Session = Depends(get_db)):
    """Get the sales invoice for a challan, if one exists."""
    inv = db.query(SalesInvoice).filter(SalesInvoice.challan_id == challan_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date.isoformat() if inv.invoice_date else None,
        "challan_id": inv.challan_id,
        "customer_id": inv.customer_id,
        "grand_total": float(inv.grand_total or 0),
    }


@router.post("/challans/{challan_id}/invoice")
def create_invoice_from_challan(challan_id: int, request: Request, db: Session = Depends(get_db)):
    """Create a sales invoice from a confirmed challan."""
    ch = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not ch:
        raise HTTPException(status_code=404, detail="Challan not found")
    if str(ch.status).lower() == "draft":
        raise HTTPException(status_code=400, detail="Challan must be confirmed first")

    # Check if invoice already exists
    existing = db.query(SalesInvoice).filter(SalesInvoice.challan_id == challan_id).first()
    if existing:
        raise HTTPException(status_code=409, detail="Invoice already exists for this challan")

    # Generate invoice number
    from backend.app.services.document_sequence import next_invoice_number
    invoice_number = next_invoice_number(db)

    # Create invoice
    inv = SalesInvoice(
        invoice_number=invoice_number,
        invoice_date=_ist_wall(),
        challan_id=ch.id,
        customer_id=ch.customer_id,
        intra_state=True,
        total_quantity=ch.total_weight,
        total_weight=ch.total_weight,
        taxable_value=D("0"),
        total_tax=D("0"),
        cgst=D("0"),
        sgst=D("0"),
        igst=D("0"),
        grand_total=D("0"),
        footer_id=ch.footer_id,
        company_terms=ch.company_terms,
    )
    db.add(inv)
    db.flush()

    # Build per-line (amount, gst_rate) pairs; refuse if any rate is unconfigured (0).
    lines = []
    for item in ch.items:
        prod = db.query(Product).filter(Product.id == item.product_id).first()
        rate = prod.gst_rate if prod else D("0")
        if not gst.is_rate_configured(rate):
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Product '{prod.name if prod else item.product_id}' has no GST rate configured. Set it in Products before invoicing.",
            )
        lines.append((D(str(item.amount)), rate))

    # Extract GST (challan amounts are GST-INCLUSIVE; tax is extracted, not added).
    extracted = gst.extract_lines(lines, intra_state=True)
    totals = extracted["totals"]

    inv.taxable_value = totals["taxable_value"]
    inv.total_tax = totals["total_tax"]
    inv.cgst = totals["cgst"]
    inv.sgst = totals["sgst"]
    inv.igst = totals["igst"]
    inv.grand_total = totals["amount"]

    # Copy challan items to invoice items with per-line GST.
    for item, line in zip(ch.items, extracted["lines"]):
        prod = db.query(Product).filter(Product.id == item.product_id).first()
        db.add(SalesInvoiceItem(
            invoice_id=inv.id,
            product_id=item.product_id,
            packaging_size_id=item.packaging_size_id,
            product_name=item.product_name,
            size_name=item.size_name,
            hsn_code=getattr(item, 'hsn_code', None),
            quantity=item.quantity,
            weight=item.weight,
            rate_per_kg=item.rate_per_kg,
            amount=item.amount,
            gst_rate=line["rate"],
            taxable_value=line["taxable_value"],
            cgst=line["cgst"],
            sgst=line["sgst"],
            igst=line["igst"],
        ))

    _audit(db, request, "sales", "invoice_create", record=inv, record_type="sales_invoice",
           new_values={"invoice_number": invoice_number, "challan_id": ch.id})
    db.commit()
    db.refresh(inv)
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "challan_id": inv.challan_id,
        "grand_total": float(inv.grand_total or 0),
        "taxable_value": float(inv.taxable_value or 0),
        "total_tax": float(inv.total_tax or 0),
        "cgst": float(inv.cgst or 0),
        "sgst": float(inv.sgst or 0),
        "igst": float(inv.igst or 0),
    }


@router.get("/payments/challan/{challan_id}")
def list_challan_payments(challan_id: int, db: Session = Depends(get_db)):
    """List customer payments for a challan."""
    payments = (
        db.query(CustomerPayment)
        .filter(CustomerPayment.challan_id == challan_id)
        .order_by(CustomerPayment.id.desc())
        .all()
    )
    return [
        {
            "id": p.id,
            "challan_id": p.challan_id,
            "amount": float(p.amount or 0),
            "payment_mode": p.payment_mode or "",
            "transaction_ref": p.transaction_ref or "",
            "payment_date": p.payment_date.isoformat() if p.payment_date else None,
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "is_archived": p.is_archived,
            "archive_reason": p.archive_reason,
        }
        for p in payments
    ]


def _challan_payload(payload) -> dict:
    """Accept both a Pydantic payload and a plain dict from callers/tests."""
    if payload is None:
        return {}
    return payload if isinstance(payload, dict) else payload.dict(exclude_unset=True)


def _challan_totals(ch):
    """Recompute header totals from the item rows."""
    total_weight = _ch_dec(0)
    total_price = _ch_dec(0)
    for it in ch.items:
        total_weight += _ch_dec(it.weight)
        total_price += _ch_dec(it.amount)
    ch.total_weight = total_weight
    ch.total_price = total_price


def _ch_dec(value):
    from decimal import Decimal
    if value is None or value == "":
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal("0")


    from decimal import Decimal
    if value is None or value == "":
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal("0")


@router.post("/challans", response_model=SalesChallanSchema)
def create_challan(challan: SalesChallanCreate, request: Request, db: Session = Depends(get_db)):
    ch = _challan_payload(challan)
    customer = db.query(Customer).filter(Customer.id == ch.get("customer_id")).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    from backend.app.services.document_sequence import next_challan_number
    manual_number = (ch.get("challan_number") or "").strip()
    if manual_number:
        existing = db.query(SalesChallan).filter(
            func.lower(SalesChallan.challan_number) == manual_number.lower()
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail="Challan number already exists")
        challan_number = manual_number
    else:
        challan_number = next_challan_number(db)

    challan_date = ch.get("challan_date")
    if isinstance(challan_date, str):
        from datetime import datetime
        challan_date = datetime.fromisoformat(challan_date)

    items = ch.get("items") or []
    total_weight = _ch_dec(0)
    total_price = _ch_dec(0)
    rows = []
    for item in items:
        qty = _ch_dec(item.get("quantity"))
        weight = _ch_dec(item.get("weight"))
        if not weight:
            size = db.query(PackagingSize).filter(PackagingSize.id == item.get("packaging_size_id")).first()
            if not size:
                raise HTTPException(status_code=400, detail="Packaging size not found")
            if not size.is_active:
                raise HTTPException(status_code=400, detail="Packaging size is not active")
            if size and size.weight_in_kg:
                weight = qty * _ch_dec(size.weight_in_kg)
        rate = _ch_dec(item.get("rate_per_kg", item.get("rate", 0)))
        amount = _ch_dec(item.get("amount"))
        if not amount:
            amount = weight * rate
        total_weight += weight
        total_price += amount
        prod = db.query(Product).filter(Product.id == item.get("product_id")).first()
        size_row = db.query(PackagingSize).filter(PackagingSize.id == item.get("packaging_size_id")).first()
        rows.append({
            "product_id": item.get("product_id"),
            "packaging_size_id": item.get("packaging_size_id"),
            "product_name": prod.name if prod else "",
            "size_name": size_row.size_name if size_row else "",
            "quantity": qty,
            "weight": weight,
            "rate_per_kg": rate,
            "amount": amount,
            "hsn_code": item.get("hsn_code") or (prod.hsn_code if prod else None),
        })

    c = SalesChallan(
        challan_number=challan_number,
        customer_id=ch.get("customer_id"),
        challan_date=challan_date,
        status=ChallanStatus.DRAFT,
        total_price=total_price,
        total_weight=total_weight,
        notes=ch.get("notes"),
        footer_id=ch.get("footer_id"),
    )
    db.add(c)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Challan number '{challan_number}' already exists",
        )
    for r in rows:
        db.add(SalesChallanItem(challan_id=c.id, **r))

    _audit(db, request, "sales", "create", record=c, record_type="sales_challan", new_values={"challan_number": challan_number, "customer_id": c.customer_id})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Challan number '{challan_number}' already exists",
        )
    db.refresh(c)
    return _challan_dict(c, db)


def _challan_dict(c, db=None):
    # Query items fresh from the database to avoid SQLAlchemy session expiry
    # after db.commit() which can leave relationship attributes stale/None.
    if db is not None:
        items = (
            db.query(SalesChallanItem)
            .filter(SalesChallanItem.challan_id == c.id)
            .order_by(SalesChallanItem.id)
            .all()
        )
        items_data = [
            {
                "id": it.id,
                "product_id": it.product_id,
                "packaging_size_id": it.packaging_size_id,
                "product_name": it.product_name or "",
                "size_name": it.size_name or "",
                "hsn_code": it.hsn_code or "",
                "quantity": float(it.quantity or 0),
                "weight": float(it.weight or 0),
                "rate_per_kg": float(it.rate_per_kg or 0),
                "amount": float(it.amount or 0),
            }
            for it in items
        ]
    else:
        items_data = c.items or []
    return {
        "id": c.id,
        "challan_number": c.challan_number,
        "challan_date": c.challan_date,
        "customer_id": c.customer_id,
        "status": c.status.value if c.status else None,
        "total_weight": c.total_weight,
        "total_price": c.total_price,
        "paid_amount": c.paid_amount,
        "outstanding_amount": c.outstanding_amount,
        "notes": c.notes,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "dispatched_at": c.dispatched_at,
        "items": items_data,
        "total_in_words": amount_in_words(c.total_price or 0),
    }


@router.put("/challans/{challan_id}", response_model=SalesChallanSchema)
def update_challan(challan_id: int, challan, request: Request, db: Session = Depends(get_db)):
    c = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Challan not found")
    _reject_if_archived(c, "challan")
    if c.status != ChallanStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Only DRAFT challans can be edited")
    reason = ""

    data = _challan_payload(challan)
    for field, value in data.items():
        if value is not None and field != "items" and hasattr(c, field):
            setattr(c, field, value)

    # Update items if provided
    if data.get("items") is not None:
        existing_items = db.query(SalesChallanItem).filter(SalesChallanItem.challan_id == challan_id).all()
        for item in existing_items:
            db.delete(item)
        for item in data["items"]:
            qty = _ch_dec(item.get("quantity"))
            weight = _ch_dec(item.get("weight"))
            rate = _ch_dec(item.get("rate_per_kg", item.get("rate", 0)))
            amount = _ch_dec(item.get("amount")) or weight * rate
            prod = db.query(Product).filter(Product.id == item.get("product_id")).first()
            size_row = db.query(PackagingSize).filter(PackagingSize.id == item.get("packaging_size_id")).first()
            db.add(SalesChallanItem(
                challan_id=c.id,
                product_id=item.get("product_id"),
                packaging_size_id=item.get("packaging_size_id"),
                product_name=prod.name if prod else "",
                size_name=size_row.size_name if size_row else "",
                hsn_code=item.get("hsn_code") or (prod.hsn_code if prod else None),
                quantity=qty,
                weight=weight,
                rate_per_kg=rate,
                amount=amount,
            ))
        db.flush()
        _challan_totals(c)

    _audit(db, request, "sales", "update", record=c, record_type="sales_challan", new_values={"challan_number": c.challan_number}, notes=reason)
    db.commit()
    db.refresh(c)
    return _challan_dict(c, db)


def _draft_gate(c):
    """Draft-only edits: refuse once confirmed or dispatched."""
    if c.status != ChallanStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Only DRAFT challans can be edited")
    if c.dispatched_at:
        raise HTTPException(status_code=409, detail="Dispatched challans cannot be edited")


@router.put("/challans/{challan_id}/draft", response_model=SalesChallanSchema)
def update_draft_challan(challan_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Header-only edit of a draft challan. Buyer snapshot follows the customer."""
    c = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Challan not found")
    _reject_if_archived(c, "challan")
    _draft_gate(c)

    data = payload or {}
    if "customer_id" in data and data["customer_id"] != c.customer_id:
        customer = db.query(Customer).filter(Customer.id == data["customer_id"]).first()
        if not customer:
            raise HTTPException(status_code=404, detail="Customer not found")
        c.customer_id = customer.id
        from backend.app.services import challan_snapshot as snap
        snap.apply_snapshot(c, snap.company_profile(db), customer)
    if "challan_date" in data and data["challan_date"]:
        from datetime import datetime
        c.challan_date = (
            datetime.fromisoformat(data["challan_date"])
            if isinstance(data["challan_date"], str) else data["challan_date"]
        )
    if "notes" in data:
        c.notes = data["notes"]

    _audit(db, request, "sales", "draft_header_update", record=c, record_type="sales_challan",
           new_values={"customer_id": c.customer_id, "notes": c.notes})
    db.commit()
    db.refresh(c)
    return _challan_dict(c, db)


@router.put("/challans/{challan_id}/items/{item_id}/draft")
def update_draft_challan_item(challan_id: int, item_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Qty/rate edit on one draft line; header totals recomputed."""
    c = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Challan not found")
    _reject_if_archived(c, "challan")
    _draft_gate(c)
    row = db.query(SalesChallanItem).filter(
        SalesChallanItem.id == item_id, SalesChallanItem.challan_id == challan_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Challan item not found")

    data = payload or {}
    if "quantity" in data and data["quantity"] is not None:
        row.quantity = _ch_dec(data["quantity"])
        size = db.query(PackagingSize).filter(PackagingSize.id == row.packaging_size_id).first()
        if size and size.weight_in_kg:
            row.weight = row.quantity * _ch_dec(size.weight_in_kg)
    if "rate_per_kg" in data and data["rate_per_kg"] is not None:
        row.rate_per_kg = _ch_dec(data["rate_per_kg"])
    row.amount = _ch_dec(row.weight) * _ch_dec(row.rate_per_kg)

    _challan_totals(c)
    _audit(db, request, "sales", "draft_line_update", record=c, record_type="sales_challan",
           new_values={"item_id": item_id, "quantity": row.quantity, "rate_per_kg": row.rate_per_kg})
    db.commit()
    db.refresh(c)
    return {"status": "updated", "id": row.id}


@router.delete("/challans/{challan_id}")
def archive_challan(challan_id: int, request: Request, db: Session = Depends(get_db)):
    c = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Challan not found")
    if c.status != ChallanStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Only DRAFT challans can be archived")
    reason = ""
    if not _archive_record(db, request, c, "sales", "sales_challan"):
        raise HTTPException(status_code=409, detail="Challan already archived")
    _audit(db, request, "sales", "archive", record=c, record_type="sales_challan", old_values={"is_archived": False}, new_values={"is_archived": True}, notes=reason)
    db.commit()
    return {"status": "archived", "id": challan_id}


@router.post("/challans/{challan_id}/restore")
def restore_challan(challan_id: int, request: Request, db: Session = Depends(get_db)):
    c = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Challan not found")
    reason = ""
    if not _restore_record(db, request, c, "sales", "sales_challan"):
        raise HTTPException(status_code=409, detail="Challan is not archived")
    _audit(db, request, "sales", "restore", record=c, record_type="sales_challan", old_values={"is_archived": True}, new_values={"is_archived": False}, notes=reason)
    db.commit()
    return {"status": "restored", "id": challan_id}


@router.put("/challans/{challan_id}/status")
def update_challan_status(challan_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    c = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Challan not found")
    _reject_if_archived(c, "challan")
    reason = ""

    new_status = ChallanStatus(payload.get("status"))
    old_status = c.status

    if new_status == ChallanStatus.CONFIRMED and old_status != ChallanStatus.CONFIRMED:
        # Credit limit enforcement: refuse confirmation when the new
        # outstanding would exceed the customer's credit limit, unless the
        # session is in Editor Mode (then allow and audit the override).
        customer = (
            db.query(Customer).filter(Customer.id == c.customer_id).first()
            if c.customer_id else None
        )
        if customer:
            credit_limit = customer.credit_limit or D("0")
            if credit_limit > D("0"):
                projected = (customer.outstanding_balance or D("0")) + c.total_price
                if projected > credit_limit:
                    excess = projected - credit_limit
                    payload = _request_payload(request)
                    if not (payload and payload.get("editor")):
                        raise HTTPException(
                            status_code=400,
                            detail=f"Credit limit exceeded by {excess:,.2f}",
                        )
                    _audit(
                        db, request, "sales", "credit_limit_override",
                        record=c, record_type="sales_challan",
                        old_values={"credit_limit": str(credit_limit)},
                        new_values={
                            "projected_outstanding": str(projected),
                            "credit_limit_override": str(excess),
                        },
                        notes=f"Credit limit overridden by {excess:,.2f}",
                    )
        # Confirm: post stock movements and create receivable
        post_challan_sales_movements(db, c, c.items)
        c.confirmed_at = _ist_wall()
        c.outstanding_amount = c.total_price
    elif new_status == ChallanStatus.DISPATCHED:
        c.dispatched_at = _ist_wall()
    elif new_status == ChallanStatus.DELIVERED:
        c.delivered_at = _ist_wall()

    c.status = new_status
    _audit(db, request, "sales", "status_change", record=c, record_type="sales_challan", old_values={"status": old_status.value}, new_values={"status": new_status.value}, notes=reason)
    db.commit()
    db.refresh(c)
    return _challan_dict(c, db)


@router.post("/challans/{challan_id}/dispatch")
def dispatch_challan(challan_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Dispatch a confirmed challan: set dispatched_at, transporter, vehicle_no."""
    c = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Challan not found")
    _reject_if_archived(c, "challan")
    if c.status != ChallanStatus.CONFIRMED:
        raise HTTPException(status_code=400, detail="Challan must be confirmed before dispatch")
    if c.dispatched_at:
        raise HTTPException(status_code=400, detail="Challan already dispatched")

    dispatch_date = payload.get("dispatch_date")
    if isinstance(dispatch_date, str):
        dispatch_date = datetime.fromisoformat(dispatch_date) if dispatch_date else None
    if dispatch_date is None:
        dispatch_date = _ist_wall()

    c.dispatched_at = dispatch_date
    c.transporter = payload.get("transporter")
    c.vehicle_no = payload.get("vehicle_no")
    old_status = c.status
    c.status = ChallanStatus.DISPATCHED
    _audit(db, request, "sales", "dispatch", record=c, record_type="sales_challan",
           old_values={"status": old_status.value},
           new_values={"status": "dispatched", "transporter": c.transporter, "vehicle_no": c.vehicle_no},
           notes=f"Dispatched via {c.transporter or '—'}, vehicle {c.vehicle_no or '—'}")
    db.commit()
    db.refresh(c)
    return _challan_dict(c, db)


@router.post("/challans/{challan_id}/deliver")
def deliver_challan(challan_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Mark a dispatched challan as delivered: set delivered_at."""
    c = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Challan not found")
    _reject_if_archived(c, "challan")
    if c.status != ChallanStatus.DISPATCHED:
        raise HTTPException(status_code=400, detail="Challan must be dispatched before delivery")
    if c.delivered_at:
        raise HTTPException(status_code=400, detail="Challan already delivered")

    c.delivered_at = _ist_wall()
    c.status = ChallanStatus.DELIVERED
    _audit(db, request, "sales", "deliver", record=c, record_type="sales_challan",
           old_values={"status": "dispatched"},
           new_values={"status": "delivered", "delivered_at": c.delivered_at.isoformat() if c.delivered_at else None},
           notes="Delivered to customer")
    db.commit()
    db.refresh(c)
    return _challan_dict(c, db)


@router.put("/challans/{challan_id}/reopen")
def reopen_challan(challan_id: int, request: Request, db: Session = Depends(get_db)):
    """Reopen a closed challan, restoring the status the books imply.

    Never moves stock or money. Refused when not closed (400) or archived (409).
    """
    c = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Challan not found")
    if c.status != ChallanStatus.CLOSED:
        raise HTTPException(status_code=400, detail="Challan is not closed")
    if c.is_archived:
        raise HTTPException(status_code=409, detail="Challan is archived")
    reason = ""
    old_status = c.status
    # create_customer_payment reduces outstanding_amount but never sets paid_amount,
    # so infer the pre-close status from outstanding_amount + payment presence.
    has_returns = db.query(SalesReturn).filter(
        SalesReturn.challan_id == c.id,
        SalesReturn.status == ReturnStatus.CONFIRMED,
    ).first()
    if c.outstanding_amount and c.outstanding_amount == c.total_price:
        new_status = ChallanStatus.CONFIRMED
    elif c.outstanding_amount and c.outstanding_amount > 0:
        new_status = ChallanStatus.PARTIALLY_RETURNED if has_returns else ChallanStatus.PARTIALLY_PAID
    elif c.total_price and c.total_price > 0:
        # outstanding_amount == 0 with a positive total: fully paid via payments,
        # or a draft closed directly. Payments distinguish the two.
        has_payments = db.query(CustomerPayment).filter(
            CustomerPayment.challan_id == c.id,
        ).first()
        new_status = ChallanStatus.PAID if has_payments else ChallanStatus.DRAFT
    else:
        new_status = ChallanStatus.DRAFT
    c.status = new_status
    _audit(db, request, "sales", "reopen", record=c, record_type="sales_challan", old_values={"status": old_status.value}, new_values={"status": new_status.value}, notes=reason)
    db.commit()
    db.refresh(c)
    return _challan_dict(c, db)


@router.delete("/challans/{challan_id}/permanent")
def delete_challan_permanently(challan_id: int, request: Request, db: Session = Depends(get_db)):
    """Permanently delete a draft challan and its items.

    Refused with 409 when an invoice, payment, or stock posting blocks it.
    """
    c = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Challan not found")
    if c.status != ChallanStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Only draft challans can be deleted")
    invoice = db.query(SalesInvoice).filter(SalesInvoice.challan_id == challan_id).first()
    if invoice:
        raise HTTPException(status_code=409, detail=f"Cannot delete: invoice {invoice.invoice_number} exists for this challan")
    if db.query(CustomerPayment).filter(CustomerPayment.challan_id == challan_id).first():
        raise HTTPException(status_code=409, detail="Cannot delete: payments exist for this challan")
    if db.query(FinishedProductStockMovement).filter(
        FinishedProductStockMovement.reference_type == "sales_challan",
        FinishedProductStockMovement.reference_id == challan_id,
    ).first():
        raise HTTPException(status_code=409, detail="Cannot delete: stock movements exist for this challan")
    items_removed = db.query(SalesChallanItem).filter(SalesChallanItem.challan_id == challan_id).count()
    db.delete(c)
    db.commit()
    return {"status": "deleted", "items_removed": items_removed}


# Sales Invoice
@router.post("/sales-invoices", response_model=SalesInvoiceSchema)
def create_sales_invoice(payload: dict, request: Request, db: Session = Depends(get_db)):
    """Create a sales invoice from a confirmed challan."""
    challan_id = payload.get("challan_id")
    if not challan_id:
        raise HTTPException(status_code=400, detail="challan_id required")
    
    ch = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not ch:
        raise HTTPException(status_code=404, detail="Challan not found")
    if str(ch.status).lower() == "draft":
        raise HTTPException(status_code=400, detail="Challan must be confirmed first")
    
    # Check if invoice already exists
    existing = db.query(SalesInvoice).filter(SalesInvoice.challan_id == challan_id).first()
    if existing:
        raise HTTPException(status_code=409, detail="Invoice already exists for this challan")
    
    # Generate invoice number
    from backend.app.services.document_sequence import next_invoice_number
    invoice_number = next_invoice_number(db)
    
    inv = SalesInvoice(
        invoice_number=invoice_number,
        invoice_date=_ist_wall(),
        challan_id=ch.id,
        customer_id=ch.customer_id,
        intra_state=True,
        total_quantity=ch.total_weight,
        total_weight=ch.total_weight,
        taxable_value=D("0"),
        total_tax=D("0"),
        cgst=D("0"),
        sgst=D("0"),
        igst=D("0"),
    )
    db.add(inv)
    db.flush()

    # Build per-line (amount, gst_rate) pairs; refuse if any rate is unconfigured (0).
    lines = []
    for item in ch.items:
        prod = db.query(Product).filter(Product.id == item.product_id).first()
        rate = prod.gst_rate if prod else D("0")
        if not gst.is_rate_configured(rate):
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Product '{prod.name if prod else item.product_id}' has no GST rate configured. Set it in Products before invoicing.",
            )
        lines.append((D(str(item.amount)), rate))

    # Extract GST (challan amounts are GST-INCLUSIVE; tax is extracted, not added).
    extracted = gst.extract_lines(lines, intra_state=True)
    totals = extracted["totals"]

    inv.taxable_value = totals["taxable_value"]
    inv.total_tax = totals["total_tax"]
    inv.cgst = totals["cgst"]
    inv.sgst = totals["sgst"]
    inv.igst = totals["igst"]
    inv.grand_total = totals["amount"]

    # Copy challan items to invoice items with per-line GST.
    for item, line in zip(ch.items, extracted["lines"]):
        prod = db.query(Product).filter(Product.id == item.product_id).first()
        db.add(SalesInvoiceItem(
            invoice_id=inv.id,
            product_id=item.product_id,
            packaging_size_id=item.packaging_size_id,
            product_name=item.product_name,
            size_name=item.size_name,
            hsn_code=getattr(item, 'hsn_code', None),
            quantity=item.quantity,
            weight=item.weight,
            rate_per_kg=item.rate_per_kg,
            amount=item.amount,
            gst_rate=line["rate"],
            taxable_value=line["taxable_value"],
            cgst=line["cgst"],
            sgst=line["sgst"],
            igst=line["igst"],
        ))

    _audit(db, request, "sales", "invoice_create", record=inv, record_type="sales_invoice",
           new_values={"invoice_number": invoice_number, "challan_id": ch.id})
    db.commit()
    db.refresh(inv)
    return inv


@router.get("/invoices")
def list_sales_invoices(db: Session = Depends(get_db)):
    """List sales invoices with customer and challan for the invoices page."""
    rows = (
        db.query(SalesInvoice, Customer, SalesChallan)
        .join(Customer, SalesInvoice.customer_id == Customer.id)
        .join(SalesChallan, SalesInvoice.challan_id == SalesChallan.id)
        .order_by(SalesInvoice.id.desc())
        .all()
    )
    return [
        {
            "id": inv.id,
            "invoice_number": inv.invoice_number,
            "invoice_date": inv.invoice_date.isoformat() if inv.invoice_date else None,
            "created_at": inv.invoice_date.isoformat() if inv.invoice_date else None,
            "customer_name": cust.name,
            "challan_number": ch.challan_number,
            "challan_id": ch.id,
            "grand_total": float(inv.grand_total or 0),
            "cgst": float(inv.cgst or 0),
            "sgst": float(inv.sgst or 0),
            "igst": float(inv.igst or 0),
            "is_archived": inv.is_archived,
        }
        for inv, cust, ch in rows
    ]


@router.get("/invoices/{inv_id}")
def get_sales_invoice(inv_id: int, db: Session = Depends(get_db)):
    """Get a single sales invoice with its line items (for the print view)."""
    inv = db.query(SalesInvoice).filter(SalesInvoice.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return _invoice_to_dict(inv, db)


@router.put("/invoices/{inv_id}/company-header")
def update_invoice_company_header(inv_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Edit the invoice's own company header so it can differ from the challan.

    Requires Editor Mode (PUT). Fields mirror the company profile: name,
    address, GSTIN, phone, email, terms. Blank fields fall back to the live
    company profile at print time.
    """
    inv = db.query(SalesInvoice).filter(SalesInvoice.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    for field in ("company_name", "company_address", "company_gstin", "company_phone", "company_email", "company_terms"):
        if field in payload:
            setattr(inv, field, (payload.get(field) or "").strip() or None)
    _audit(db, request, "sales", "invoice_header_update", record=inv, record_type="sales_invoice",
           new_values={f: getattr(inv, f) for f in ("company_name", "company_gstin")})
    db.commit()
    return {"status": "updated", "id": inv.id}


def search_all(db, q: str = "", include_payments: bool = True, include_expenses: bool = True) -> dict:
    """Global search across masters, challans, invoices, payments and expenses.

    Payments are matched by their display code (RCPT-##### / PAY-#####).
    Expenses are matched by description, capped at 8. Blank query returns
    empty groups. The flags let callers (e.g. a restricted profile) drop
    whole groups.
    """
    q = (q or "").strip()
    result = {
        "customers": [],
        "challans": [],
        "invoices": [],
        "products": [],
        "suppliers": [],
        "payments": [],
        "expenses": [],
        "raw_materials": [],
        "employees": [],
        "purchase_invoices": [],
        "production_entries": [],
    }
    if not q:
        return result
    like = f"%{q}%"

    customers = db.query(Customer).filter(Customer.name.ilike(like)).limit(20).all()
    result["customers"] = [
        {"name": c.name, "company": c.company_name or "", "contact": c.contact_number or ""}
        for c in customers
    ]

    challans = (
        db.query(SalesChallan)
        .filter(SalesChallan.challan_number.ilike(like))
        .limit(20)
        .all()
    )
    result["challans"] = [
        {
            "number": c.challan_number,
            "customer": c.customer.name if c.customer else "",
            "status": c.status or "",
        }
        for c in challans
    ]

    invoices = (
        db.query(SalesInvoice)
        .filter(SalesInvoice.invoice_number.ilike(like))
        .limit(20)
        .all()
    )
    result["invoices"] = [{"number": inv.invoice_number, "supplier": ""} for inv in invoices]

    products = db.query(Product).filter(Product.name.ilike(like)).limit(20).all()
    result["products"] = [{"name": p.name} for p in products]

    suppliers = db.query(Supplier).filter(Supplier.name.ilike(like)).limit(20).all()
    result["suppliers"] = [
        {"name": s.name, "company": s.company_name or "", "contact": s.contact_number or ""}
        for s in suppliers
    ]

    if include_payments:
        code = re.match(r"^(RCPT|PAY)-(\d{1,6})$", q)
        if code:
            kind, num = code.group(1), int(code.group(2))
            if kind == "RCPT":
                p = db.query(CustomerPayment).filter(CustomerPayment.id == num).first()
                if p:
                    ch = db.query(SalesChallan).filter(SalesChallan.id == p.challan_id).first()
                    result["payments"] = [
                        {
                            "code": f"RCPT-{p.id:04d}",
                            "kind": "receipt",
                            "id": p.id,
                            "challan_id": p.challan_id,
                            "invoice_id": None,
                            "customer": ch.customer.name if ch and ch.customer else "",
                            "supplier": "",
                            "amount": float(p.amount or 0),
                            "date": p.payment_date.isoformat() if p.payment_date else None,
                        }
                    ]
            else:
                p = db.query(SupplierPayment).filter(SupplierPayment.id == num).first()
                if p:
                    inv = db.query(PurchaseInvoice).filter(PurchaseInvoice.id == p.purchase_invoice_id).first()
                    result["payments"] = [
                        {
                            "code": f"PAY-{p.id:04d}",
                            "kind": "payment",
                            "id": p.id,
                            "challan_id": None,
                            "invoice_id": p.purchase_invoice_id,
                            "customer": "",
                            "supplier": inv.supplier.name if inv and inv.supplier else "",
                            "amount": float(p.amount or 0),
                            "date": p.payment_date.isoformat() if p.payment_date else None,
                        }
                    ]

    if include_expenses:
        expense_rows = (
            db.query(Expense, ExpenseCategory)
            .outerjoin(ExpenseCategory, Expense.category_id == ExpenseCategory.id)
            .filter(Expense.description.ilike(like))
            .order_by(Expense.date.desc())
            .limit(8)
            .all()
        )
        result["expenses"] = [
            {
                "description": e.description,
                "category": c.name if c else "",
                "date": e.date.isoformat() if e.date else None,
                "amount": float(e.amount or 0),
            }
            for e, c in expense_rows
        ]

    # Raw materials — matched by name
    rm_rows = (
        db.query(RawMaterial)
        .filter(RawMaterial.name.ilike(like))
        .limit(20)
        .all()
    )
    result["raw_materials"] = [
        {"name": rm.name} for rm in rm_rows
    ]

    # Employees — matched by name
    emp_rows = (
        db.query(Employee)
        .filter(Employee.name.ilike(like))
        .limit(20)
        .all()
    )
    result["employees"] = [
        {"name": e.name} for e in emp_rows
    ]

    # Purchase invoices — matched by invoice number
    pi_rows = (
        db.query(PurchaseInvoice)
        .filter(PurchaseInvoice.invoice_number.ilike(like))
        .limit(20)
        .all()
    )
    result["purchase_invoices"] = [
        {"number": pi.invoice_number, "supplier": pi.supplier.name if pi.supplier else ""}
        for pi in pi_rows
    ]

    # Production entries — matched by production number
    pe_rows = (
        db.query(ProductionEntry)
        .filter(ProductionEntry.production_number.ilike(like))
        .limit(20)
        .all()
    )
    result["production_entries"] = [
        {"number": pe.production_number, "product": pe.product.name if pe.product else ""}
        for pe in pe_rows
    ]

    return result


# Customer Payment
@router.post("/customer-payments", response_model=CustomerPaymentSchema)
def create_customer_payment(payload: dict, request: Request, db: Session = Depends(get_db)):
    """Record a customer payment against a challan."""
    challan_id = payload.get("challan_id")
    amount = payload.get("amount")
    payment_date = payload.get("payment_date")
    payment_mode = payload.get("payment_mode", "cash")
    transaction_ref = payload.get("transaction_ref")
    notes = payload.get("notes")
    
    if not challan_id or amount is None:
        raise HTTPException(status_code=400, detail="challan_id and amount required")
    
    ch = db.query(SalesChallan).filter(SalesChallan.id == challan_id).first()
    if not ch:
        raise HTTPException(status_code=404, detail="Challan not found")
    
    # Parse date — store full datetime (not just date) so dashboard month
    # comparisons (payment_date >= month_start) work correctly. Storing a
    # bare date object in a DateTime(timezone=True) column can cause SQLite
    # to store a date string ("2026-11-01") which fails >= comparison against
    # a datetime string ("2026-11-01 00:00:00") on the 1st of the month.
    if isinstance(payment_date, str):
        payment_date = datetime.fromisoformat(payment_date)
    elif payment_date is None:
        payment_date = _ist_wall()
    
    pay = CustomerPayment(
        challan_id=ch.id,
        payment_date=payment_date,
        amount=amount,
        payment_mode=payment_mode,
        transaction_ref=transaction_ref,
        notes=notes,
    )
    db.add(pay)
    
    # Update outstanding amount
    amt = D(str(amount or 0))
    ch.outstanding_amount = max(D("0"), (ch.outstanding_amount or D("0")) - amt)
    ch.paid_amount = (ch.paid_amount or D("0")) + amt
    if ch.outstanding_amount == D("0"):
        ch.status = ChallanStatus.PAID
    elif ch.outstanding_amount < ch.total_price:
        # If confirmed returns exist on this challan, status reflects returns not payments.
        has_returns = db.query(SalesReturn).filter(
            SalesReturn.challan_id == ch.id,
            SalesReturn.status == ReturnStatus.CONFIRMED,
        ).first()
        ch.status = ChallanStatus.PARTIALLY_RETURNED if has_returns else ChallanStatus.PARTIALLY_PAID
    
    _audit(db, request, "sales", "payment_create", record=pay, record_type="customer_payment",
           new_values={"challan_id": ch.id, "amount": float(amount)})
    db.commit()
    db.refresh(pay)
    return {"amount": float(pay.amount), "id": pay.id, "challan_id": pay.challan_id, "payment_date": pay.payment_date.isoformat() if pay.payment_date else None, "payment_mode": pay.payment_mode}


@router.put("/customer-payments/{payment_id}")
def update_payment(payment_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Edit a customer payment; change note required."""
    pay = db.query(CustomerPayment).filter(CustomerPayment.id == payment_id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Payment not found")
    reason = _change_reason(request, payload)
    _reject_if_archived(pay, "customer payment")
    old_amount = pay.amount
    if "amount" in payload and payload["amount"] is not None:
        pay.amount = D(str(payload["amount"]))
    if "payment_mode" in payload and payload["payment_mode"] is not None:
        pay.payment_mode = payload["payment_mode"]
    if "notes" in payload:
        pay.notes = payload["notes"]
    if "transaction_ref" in payload:
        pay.transaction_ref = payload["transaction_ref"]
    if "payment_date" in payload:
        pay.payment_date = datetime.fromisoformat(payload["payment_date"]) if isinstance(payload["payment_date"], str) else payload["payment_date"]
    # Recompute challan outstanding/paid from the delta
    ch = db.query(SalesChallan).filter(SalesChallan.id == pay.challan_id).first()
    if ch:
        headroom = (ch.total_price or D("0")) - (ch.paid_amount or D("0")) + old_amount
        if pay.amount > headroom:
            raise HTTPException(status_code=400, detail="Payment exceeds challan total")
        delta = pay.amount - old_amount
        ch.outstanding_amount = max(D("0"), (ch.outstanding_amount or D("0")) - delta)
        ch.paid_amount = max(D("0"), (ch.paid_amount or D("0")) + delta)
        if ch.outstanding_amount == D("0"):
            ch.status = ChallanStatus.PAID
        elif ch.outstanding_amount < ch.total_price:
            has_returns = db.query(SalesReturn).filter(
                SalesReturn.challan_id == ch.id,
                SalesReturn.status == ReturnStatus.CONFIRMED,
            ).first()
            ch.status = ChallanStatus.PARTIALLY_RETURNED if has_returns else ChallanStatus.PARTIALLY_PAID
        else:
            ch.status = ChallanStatus.CONFIRMED
    _audit(db, request, "sales", "update", record=pay, record_type="customer_payment",
           old_values={"amount": float(old_amount)}, new_values={"amount": float(pay.amount)}, notes=reason)
    db.commit()
    db.refresh(pay)
    return {"amount": float(pay.amount), "id": pay.id, "challan_id": pay.challan_id, "payment_date": pay.payment_date.isoformat() if pay.payment_date else None, "payment_mode": pay.payment_mode, "transaction_ref": pay.transaction_ref, "notes": pay.notes}


@router.delete("/customer-payments/{payment_id}")
def delete_payment(payment_id: int, request: Request, db: Session = Depends(get_db)):
    """Archive (soft-delete) a customer payment; change note required."""
    """Archive (soft-delete) a customer payment; change note required."""
    pay = db.query(CustomerPayment).filter(CustomerPayment.id == payment_id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Payment not found")
    reason = _change_reason(request)
    pay.is_archived = True
    pay.archive_reason = reason
    _audit(db, request, "sales", "archive", record=pay, record_type="customer_payment",
           old_values={"is_archived": False}, new_values={"is_archived": True}, notes=reason)

    # Reverse the payment's effect on the challan balance (mirrors update_payment).
    ch = db.query(SalesChallan).filter(SalesChallan.id == pay.challan_id).first()
    if ch:
        old_amount = pay.amount or D("0")
        ch.paid_amount = max(D("0"), (ch.paid_amount or D("0")) - old_amount)
        ch.outstanding_amount = max(D("0"), (ch.total_price or D("0")) - ch.paid_amount)
        if ch.outstanding_amount == D("0"):
            ch.status = ChallanStatus.PAID
        elif ch.outstanding_amount < ch.total_price:
            has_returns = db.query(SalesReturn).filter(
                SalesReturn.challan_id == ch.id,
                SalesReturn.status == ReturnStatus.CONFIRMED,
            ).first()
            ch.status = ChallanStatus.PARTIALLY_RETURNED if has_returns else ChallanStatus.PARTIALLY_PAID
        else:
            ch.status = ChallanStatus.CONFIRMED
        db.add(ch)
    db.commit()
    return {"status": "archived", "id": payment_id, "archive_reason": reason}


@router.post("/customer-payments/{payment_id}/restore")
def restore_customer_payment(payment_id: int, request: Request, db: Session = Depends(get_db)):
    """Restore (un-archive) a customer payment; reverses the archive's effect
    on the challan balance."""
    pay = db.query(CustomerPayment).filter(CustomerPayment.id == payment_id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Payment not found")
    reason = _change_reason(request)
    if not _restore_record(db, request, pay, "sales", "customer_payment"):
        raise HTTPException(status_code=409, detail="Payment is not archived")
    pay.archive_reason = None
    _audit(db, request, "sales", "restore", record=pay, record_type="customer_payment",
           old_values={"is_archived": True}, new_values={"is_archived": False}, notes=reason)

    # Re-apply the payment's effect on the challan balance.
    ch = db.query(SalesChallan).filter(SalesChallan.id == pay.challan_id).first()
    if ch:
        amt = pay.amount or D("0")
        headroom = (ch.total_price or D("0")) - (ch.paid_amount or D("0"))
        if amt > headroom:
            raise HTTPException(status_code=400, detail="Payment exceeds challan total")
        ch.paid_amount = max(D("0"), (ch.paid_amount or D("0")) + amt)
        ch.outstanding_amount = max(D("0"), (ch.total_price or D("0")) - ch.paid_amount)
        if ch.outstanding_amount == D("0"):
            ch.status = ChallanStatus.PAID
        elif ch.outstanding_amount < ch.total_price:
            has_returns = db.query(SalesReturn).filter(
                SalesReturn.challan_id == ch.id,
                SalesReturn.status == ReturnStatus.CONFIRMED,
            ).first()
            ch.status = ChallanStatus.PARTIALLY_RETURNED if has_returns else ChallanStatus.PARTIALLY_PAID
        else:
            ch.status = ChallanStatus.CONFIRMED
        db.add(ch)
    db.commit()
    return {"status": "restored", "id": payment_id}


# ---------- Sales Returns ----------
@router.post("/sales-returns", response_model=SalesReturnSchema)
def create_sales_return(payload: SalesReturnCreate, request: Request, db: Session = Depends(get_db)):
    """Create a packet return draft against a confirmed challan.

    Accepts per-product line items (which challan items are being returned and
    how many packets of each). Totals (qty/weight/amount) are computed from the
    items. The original challan is never modified — only a return row is created.
    """
    ch = db.query(SalesChallan).filter(SalesChallan.id == payload.challan_id).first()
    if not ch:
        raise HTTPException(status_code=404, detail="Challan not found")
    if ch.status == ChallanStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Can only return against a confirmed-or-later challan")
    if ch.is_archived:
        raise HTTPException(status_code=409, detail="Challan is archived")

    items = payload.items or []
    if not items:
        raise HTTPException(status_code=400, detail="At least one return item is required")

    # Build a lookup of challan items by (product_id, packaging_size_id)
    challan_items = { (it.product_id, it.packaging_size_id): it for it in ch.items }

    # Subtract already-confirmed return qty per item so total returned never
    # exceeds challan qty across multiple returns.
    already_returned = {}
    for r in db.query(SalesReturn).filter(
        SalesReturn.challan_id == ch.id,
        SalesReturn.status == ReturnStatus.CONFIRMED,
    ).all():
        for it in r.items:
            key = (it.product_id, it.packaging_size_id)
            already_returned[key] = already_returned.get(key, D("0")) + _ch_dec(it.quantity)

    total_qty = D("0")
    total_weight = D("0")
    total_amount = D("0")
    return_items = []
    for ri in items:
        key = (ri.product_id, ri.packaging_size_id)
        ch_it = challan_items.get(key)
        if not ch_it:
            raise HTTPException(status_code=400, detail=f"Product {ri.product_id} size {ri.packaging_size_id} not on this challan")
        ch_qty = _ch_dec(ch_it.quantity) - already_returned.get(key, D("0"))
        if ch_qty <= D("0"):
            raise HTTPException(status_code=409, detail=f"Product {ri.product_id} size {ri.packaging_size_id} has no returnable qty left")
        if _ch_dec(ri.quantity) <= D("0"):
            raise HTTPException(status_code=400, detail="Return qty must be greater than 0")
        if _ch_dec(ri.quantity) > ch_qty:
            raise HTTPException(status_code=400, detail=f"Return qty {ri.quantity} exceeds remaining qty {ch_qty} for product {ri.product_id}")
        # Use challan's rate_per_kg if not overridden; weight/amount from item
        rate = _ch_dec(ri.rate_per_kg) if ri.rate_per_kg else _ch_dec(ch_it.rate_per_kg)
        weight = _ch_dec(ri.weight)
        amount = weight * rate
        total_qty += _ch_dec(ri.quantity)
        total_weight += weight
        total_amount += amount
        return_items.append({
            "product_id": ri.product_id,
            "packaging_size_id": ri.packaging_size_id,
            "quantity": _ch_dec(ri.quantity),
            "weight": weight,
            "rate_per_kg": rate,
            "amount": amount,
            "product_name": ch_it.product_name,
            "size_name": ch_it.size_name,
            "hsn_code": ri.hsn_code or ch_it.hsn_code,
        })

    ret = SalesReturn(
        challan_id=ch.id,
        return_date=payload.return_date,
        qty_returned=total_qty,
        weight_returned=total_weight,
        amount_returned=total_amount,
        status=ReturnStatus.DRAFT,
        reason=payload.reason,
        created_by=_current_user(db, request).id if _current_user(db, request) else None,
    )
    db.add(ret)
    db.flush()
    for it in return_items:
        db.add(SalesReturnItem(sales_return_id=ret.id, **it))
    _audit(db, request, "sales", "return_create", record=ret, record_type="sales_return",
           new_values={"challan_id": ch.id, "qty_returned": float(ret.qty_returned), "amount_returned": float(ret.amount_returned)})
    db.commit()
    db.refresh(ret)
    return _return_dict(ret, db)


@router.get("/sales-returns", response_model=list[SalesReturnSchema])
def list_sales_returns(db: Session = Depends(get_db), include_archived: bool = False):
    """List sales returns, newest first."""
    query = db.query(SalesReturn).order_by(SalesReturn.id.desc())
    if not include_archived:
        query = query.filter(SalesReturn.is_archived == False)  # noqa: E712
    return [_return_dict(r, db) for r in query.all()]


@router.get("/sales-returns/{return_id}", response_model=SalesReturnSchema)
def get_sales_return(return_id: int, db: Session = Depends(get_db)):
    ret = db.query(SalesReturn).filter(SalesReturn.id == return_id).first()
    if not ret:
        raise HTTPException(status_code=404, detail="Sales return not found")
    return _return_dict(ret, db)


@router.put("/sales-returns/{return_id}", response_model=SalesReturnSchema)
def update_sales_return(return_id: int, payload: SalesReturnCreate, request: Request, db: Session = Depends(get_db)):
    """Edit a draft return (items, date, reason). Confirmed returns cannot be edited."""
    ret = db.query(SalesReturn).filter(SalesReturn.id == return_id).first()
    if not ret:
        raise HTTPException(status_code=404, detail="Sales return not found")
    _reject_if_archived(ret, "sales return")
    if ret.status != ReturnStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Only draft returns can be edited")

    ch = db.query(SalesChallan).filter(SalesChallan.id == ret.challan_id).first()
    items = payload.items or []
    if not items:
        raise HTTPException(status_code=400, detail="At least one return item is required")

    challan_items = { (it.product_id, it.packaging_size_id): it for it in ch.items }

    # Subtract already-confirmed returns from OTHER returns so the edited draft
    # cannot push total returned above challan qty. This draft's own items are
    # not confirmed yet, so they don't count in already_returned.
    already_returned = {}
    for r in db.query(SalesReturn).filter(
        SalesReturn.challan_id == ch.id,
        SalesReturn.status == ReturnStatus.CONFIRMED,
        SalesReturn.id != ret.id,
    ).all():
        for it in r.items:
            key = (it.product_id, it.packaging_size_id)
            already_returned[key] = already_returned.get(key, D("0")) + _ch_dec(it.quantity)

    total_qty = D("0")
    total_weight = D("0")
    total_amount = D("0")
    return_items = []
    for ri in items:
        key = (ri.product_id, ri.packaging_size_id)
        ch_it = challan_items.get(key)
        if not ch_it:
            raise HTTPException(status_code=400, detail=f"Product {ri.product_id} size {ri.packaging_size_id} not on this challan")
        ch_qty = _ch_dec(ch_it.quantity) - already_returned.get(key, D("0"))
        if ch_qty <= D("0"):
            raise HTTPException(status_code=409, detail=f"Product {ri.product_id} size {ri.packaging_size_id} has no returnable qty left")
        if _ch_dec(ri.quantity) <= D("0"):
            raise HTTPException(status_code=400, detail="Return qty must be greater than 0")
        if _ch_dec(ri.quantity) > ch_qty:
            raise HTTPException(status_code=400, detail=f"Return qty {ri.quantity} exceeds remaining qty {ch_qty} for product {ri.product_id}")
        rate = _ch_dec(ri.rate_per_kg) if ri.rate_per_kg else _ch_dec(ch_it.rate_per_kg)
        weight = _ch_dec(ri.weight)
        amount = weight * rate
        total_qty += _ch_dec(ri.quantity)
        total_weight += weight
        total_amount += amount
        return_items.append({
            "product_id": ri.product_id,
            "packaging_size_id": ri.packaging_size_id,
            "quantity": _ch_dec(ri.quantity),
            "weight": weight,
            "rate_per_kg": rate,
            "amount": amount,
            "product_name": ch_it.product_name,
            "size_name": ch_it.size_name,
            "hsn_code": ri.hsn_code or ch_it.hsn_code,
        })

    # Replace existing return items (draft only)
    db.query(SalesReturnItem).filter(SalesReturnItem.sales_return_id == ret.id).delete()
    for it in return_items:
        db.add(SalesReturnItem(sales_return_id=ret.id, **it))

    ret.return_date = payload.return_date
    ret.qty_returned = total_qty
    ret.weight_returned = total_weight
    ret.amount_returned = total_amount
    ret.reason = payload.reason

    _audit(db, request, "sales", "return_update", record=ret, record_type="sales_return",
           new_values={"challan_id": ch.id, "qty_returned": float(ret.qty_returned), "amount_returned": float(ret.amount_returned)})
    db.commit()
    db.refresh(ret)
    return _return_dict(ret, db)


@router.post("/sales-returns/{return_id}/confirm", response_model=SalesReturnSchema)
def confirm_sales_return(return_id: int, request: Request, db: Session = Depends(get_db)):
    """Confirm a draft return: reverse stock (RETURN movement, stock IN) and
    reduce customer receivable on the original challan."""
    ret = db.query(SalesReturn).filter(SalesReturn.id == return_id).first()
    if not ret:
        raise HTTPException(status_code=404, detail="Sales return not found")
    _reject_if_archived(ret, "sales return")
    if ret.status != ReturnStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Return already confirmed")

    ch = db.query(SalesChallan).filter(SalesChallan.id == ret.challan_id).first()
    if not ch:
        raise HTTPException(status_code=404, detail="Challan not found")

    # Reverse stock: post RETURN movements (stock IN) via the single writer.
    # Uses the return's own per-product items (exact qty/weight per item),
    # not proportional distribution across all challan items.
    post_challan_return_movements(db, ret, ret.items)

    # Reduce customer receivable: outstanding goes down by amount_returned
    amt = _ch_dec(ret.amount_returned)
    ch.outstanding_amount = max(D("0"), (ch.outstanding_amount or D("0")) - amt)
    ch.paid_amount = max(D("0"), (ch.paid_amount or D("0")))  # paid unchanged; credit reduces outstanding
    if ch.outstanding_amount == D("0"):
        ch.status = ChallanStatus.PAID
    elif ch.outstanding_amount < ch.total_price:
        # A confirmed return reduces outstanding via credit, not payment.
        # Use PARTIALLY_RETURNED so the challan status reflects that returns exist.
        ch.status = ChallanStatus.PARTIALLY_RETURNED

    ret.status = ReturnStatus.CONFIRMED
    _audit(db, request, "sales", "return_confirm", record=ret, record_type="sales_return",
           new_values={"challan_id": ch.id, "amount_returned": float(ret.amount_returned),
                       "challan_outstanding_after": float(ch.outstanding_amount)})
    db.commit()
    db.refresh(ret)
    return _return_dict(ret, db)


@router.delete("/sales-returns/{return_id}")
def archive_sales_return(return_id: int, request: Request, db: Session = Depends(get_db)):
    """Archive a draft return. Confirmed returns cannot be archived (audit)."""
    ret = db.query(SalesReturn).filter(SalesReturn.id == return_id).first()
    if not ret:
        raise HTTPException(status_code=404, detail="Sales return not found")
    if ret.status != ReturnStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Only draft returns can be archived")
    reason = _change_reason(request)
    if not _archive_record(db, request, ret, "sales", "sales_return"):
        raise HTTPException(status_code=409, detail="Return already archived")
    _audit(db, request, "sales", "return_archive", record=ret, record_type="sales_return",
           old_values={"is_archived": False}, new_values={"is_archived": True}, notes=reason)
    db.commit()
    return {"status": "archived", "id": return_id}


@router.post("/sales-returns/{return_id}/restore")
def restore_sales_return(return_id: int, request: Request, db: Session = Depends(get_db)):
    """Restore an archived draft return."""
    ret = db.query(SalesReturn).filter(SalesReturn.id == return_id).first()
    if not ret:
        raise HTTPException(status_code=404, detail="Sales return not found")
    reason = _change_reason(request)
    if not _restore_record(db, request, ret, "sales", "sales_return"):
        raise HTTPException(status_code=409, detail="Return is not archived")
    _audit(db, request, "sales", "return_restore", record=ret, record_type="sales_return",
           old_values={"is_archived": True}, new_values={"is_archived": False}, notes=reason)
    db.commit()
    return {"status": "restored", "id": return_id}


def _return_dict(ret, db=None):
    if db is not None:
        ch = db.query(SalesChallan).filter(SalesChallan.id == ret.challan_id).first()
        cust = db.query(Customer).filter(Customer.id == ch.customer_id).first() if ch else None
    else:
        ch = ret.challan
        cust = ch.customer if ch else None
    return {
        "id": ret.id,
        "challan_id": ret.challan_id,
        "challan_number": ch.challan_number if ch else None,
        "customer_id": ch.customer_id if ch else None,
        "customer_name": cust.name if cust else None,
        "return_date": ret.return_date.isoformat() if ret.return_date else None,
        "qty_returned": float(ret.qty_returned or 0),
        "weight_returned": float(ret.weight_returned or 0),
        "amount_returned": float(ret.amount_returned or 0),
        "status": ret.status.value if ret.status else None,
        "reason": ret.reason,
        "created_at": ret.created_at.isoformat() if ret.created_at else None,
        "updated_at": ret.updated_at.isoformat() if ret.updated_at else None,
        "is_archived": ret.is_archived,
        "archived_at": ret.archived_at.isoformat() if ret.archived_at else None,
        "archived_by": ret.archived_by,
        "items": [
            {
                "id": it.id,
                "sales_return_id": it.sales_return_id,
                "product_id": it.product_id,
                "packaging_size_id": it.packaging_size_id,
                "product_name": it.product_name or "",
                "size_name": it.size_name or "",
                "hsn_code": it.hsn_code or "",
                "quantity": float(it.quantity or 0),
                "weight": float(it.weight or 0),
                "rate_per_kg": float(it.rate_per_kg or 0),
                "amount": float(it.amount or 0),
            }
            for it in (ret.items or [])
        ],
    }


@router.get("/finished-stock")
def list_finished_stock(db: Session = Depends(get_db)):
    """Reconciles with /finished-stock/balance: the balance rows' totals must
    sum to these product totals (guard test: test_agrees_with_the_existing_
    per_product_endpoint)."""
    products = {p.id: p for p in db.query(Product).filter(Product.is_active == True).all()}  # noqa: E712
    sizes = {s.id: s for s in db.query(PackagingSize).all()}
    totals = {}
    for r in (
        db.query(
            FinishedProductStockMovement.product_id,
            FinishedProductStockMovement.packaging_size_id,
            FinishedProductStockMovement.movement_type,
            func.sum(FinishedProductStockMovement.quantity).label("qty"),
        )
        .group_by(
            FinishedProductStockMovement.product_id,
            FinishedProductStockMovement.packaging_size_id,
            FinishedProductStockMovement.movement_type,
        )
        .all()
    ):
        if r.product_id not in products:
            continue
        size = sizes.get(r.packaging_size_id)
        wkg = float(size.weight_in_kg or 0) if size else 0.0
        q = float(r.qty or 0)
        if r.movement_type in (FinishedProductMovementType.PRODUCTION, FinishedProductMovementType.OPENING, FinishedProductMovementType.ADJUSTMENT):
            delta = q
        elif r.movement_type in (
            FinishedProductMovementType.SALES,
            FinishedProductMovementType.WASTAGE,
            FinishedProductMovementType.RETURN,
        ):
            delta = -q
        else:
            delta = 0.0
        totals[r.product_id] = totals.get(r.product_id, 0.0) + delta
    return [
        {
            "product_id": p.id,
            "product_name": p.name,
            "total_kg": totals.get(p.id, 0.0),
        }
        for p in products.values()
    ]


@router.get("/finished-stock/balance")
def finished_stock_balance(db: Session = Depends(get_db)):
    """Current finished stock balance per product/size.

    The ledger stores kg; packets derive from each size's own weight_in_kg.
    Every size of every active product is listed (zero balances included);
    an inactive size appears only while it still holds history. Returns
    {rows, meta} — dashboard, challans and inventory all read d.rows.
    """
    products = {p.id: p for p in db.query(Product).filter(Product.is_active == True).all()}  # noqa: E712
    sizes = {s.id: s for s in db.query(PackagingSize).all()}

    agg = {}
    for r in (
        db.query(
            FinishedProductStockMovement.product_id,
            FinishedProductStockMovement.packaging_size_id,
            FinishedProductStockMovement.movement_type,
            func.sum(FinishedProductStockMovement.quantity).label("qty"),
        )
        .group_by(
            FinishedProductStockMovement.product_id,
            FinishedProductStockMovement.packaging_size_id,
            FinishedProductStockMovement.movement_type,
        )
        .all()
    ):
        slot = agg.setdefault((r.product_id, r.packaging_size_id), {"stock_kg": 0.0, "sold_kg": 0.0, "out_kg": 0.0})
        q = float(r.qty or 0)
        if r.movement_type in (FinishedProductMovementType.PRODUCTION, FinishedProductMovementType.OPENING, FinishedProductMovementType.ADJUSTMENT):
            slot["stock_kg"] += q
        elif r.movement_type == FinishedProductMovementType.SALES:
            slot["sold_kg"] += q
            slot["out_kg"] += q
        elif r.movement_type == FinishedProductMovementType.WASTAGE:
            slot["out_kg"] += q
        elif r.movement_type == FinishedProductMovementType.RETURN:
            slot["stock_kg"] += q  # RETURN = stock IN (goods coming back from customer)

    out = []
    negative = 0
    tot = {"stock_kg": 0.0, "sold_kg": 0.0, "balance_kg": 0.0, "stock_packets": 0.0, "sold_packets": 0.0, "balance_packets": 0.0}
    for prod in products.values():
        for size in (s for s in sizes.values() if s.product_id == prod.id):
            slot = agg.get(
                (prod.id, size.id), {"stock_kg": 0.0, "sold_kg": 0.0, "out_kg": 0.0}
            )
            if not size.is_active and (prod.id, size.id) not in agg:
                continue  # retired size with no history: nothing to show
            wkg = float(size.weight_in_kg or 0)
            stock_kg = slot["stock_kg"]
            sold_kg = slot["sold_kg"]
            bal_kg = stock_kg - slot["out_kg"]
            bal_pkts = (bal_kg / wkg) if wkg else 0.0
            is_neg = bal_kg < 0
            if is_neg:
                negative += 1
            tot["stock_kg"] += stock_kg
            tot["sold_kg"] += sold_kg
            tot["balance_kg"] += bal_kg
            tot["stock_packets"] += (stock_kg / wkg) if wkg else 0.0
            tot["sold_packets"] += (sold_kg / wkg) if wkg else 0.0
            tot["balance_packets"] += bal_pkts
            out.append({
                "product_id": prod.id,
                "product_name": prod.name,
                "size_id": size.id,
                "packaging_size_id": size.id,
                "size_name": size.size_name,
                "weight_in_kg": wkg,
                "pack_weight_kg": wkg,
                "stock_packets": (stock_kg / wkg) if wkg else 0.0,
                "stock_kg": stock_kg,
                "sold_packets": (sold_kg / wkg) if wkg else 0.0,
                "sold_kg": sold_kg,
                "balance_packets": bal_pkts,
                "balance_kg": bal_kg,
                "is_negative": is_neg,
            })
    return {"rows": out, "totals": tot, "meta": {"negative_rows": negative}}


@router.post("/finished-stock/opening")
def record_opening_stock(payload: dict, request: Request, db: Session = Depends(get_db)):
    """Record opening finished stock."""
    product_id = (payload or {}).get("product_id")
    packaging_size_id = (payload or {}).get("packaging_size_id")
    packets = (payload or {}).get("packets", 0)

    if not product_id or not packaging_size_id:
        raise HTTPException(status_code=400, detail="product_id and packaging_size_id required")

    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")
    size = db.query(PackagingSize).filter(PackagingSize.id == packaging_size_id).first()
    if not size:
        raise HTTPException(status_code=404, detail="Packaging size not found")

    movement = FinishedProductStockMovement(
        product_id=product_id,
        packaging_size_id=packaging_size_id,
        movement_type=FinishedProductMovementType.OPENING,
        quantity=float(packets or 0) * float(size.weight_in_kg or 0),
        packets=int(packets or 0),
        notes="Opening stock",
    )
    db.add(movement)
    _audit(db, request, "inventory", "opening_stock", record=movement, record_type="finished_product_stock_movement", new_values={"product": prod.name, "size": size.size_name, "packets": packets})
    db.commit()
    return {"status": "recorded", "id": movement.id}


# Stock adjustments
@router.get("/stock-adjustments/reasons")
def stock_adjustment_reasons(db: Session = Depends(get_db)):
    """Distinct adjustment reasons from finished-goods and raw-material
    movements, most-recent-first, case-insensitive dedup."""
    rows = (
        db.query(FinishedProductStockMovement.notes)
        .filter(FinishedProductStockMovement.movement_type == "adjustment",
                FinishedProductStockMovement.notes.isnot(None))
        .all()
    ) + (
        db.query(RawMaterialStockMovement.notes)
        .filter(RawMaterialStockMovement.movement_type == "adjustment",
                RawMaterialStockMovement.notes.isnot(None))
        .all()
    )
    reasons, seen = [], set()
    for (note,) in rows:
        key = (note or "").strip().casefold()
        if key and key not in seen:
            seen.add(key)
            reasons.append((note or "").strip())
    return {"reasons": reasons}


@router.get("/stock-adjustments")
def list_stock_adjustments(
    db: Session = Depends(get_db),
    from_date: str | None = None,
    to_date: str | None = None,
):
    """Unified adjustment history (finished goods + raw materials), newest first.

    One list feeds both the Inventory and Raw Materials pages; each row is
    tagged kind ("Finished Goods"/"Raw Material") and pages filter on it.
    Optional ?from_date=&to_date= bounds the window on when the adjustment
    was recorded (created_at), inclusive of both ends.
    """
    from datetime import datetime

    fstart = datetime.fromisoformat(from_date) if from_date else None
    tend = None
    if to_date:
        tend = datetime.combine(date.fromisoformat(to_date), datetime.max.time())

    fg_sizes = {s.id: s.size_name for s in db.query(PackagingSize).all()}
    rows = []
    fq = db.query(FinishedProductStockMovement).filter(
        FinishedProductStockMovement.movement_type == FinishedProductMovementType.ADJUSTMENT
    )
    if fstart:
        fq = fq.filter(FinishedProductStockMovement.created_at >= fstart)
    if tend:
        fq = fq.filter(FinishedProductStockMovement.created_at <= tend)
    for m in fq.all():
        prod_name = m.product.name if m.product else None
        if prod_name:
            size_name = fg_sizes.get(m.packaging_size_id)
            item = f"{prod_name} ({size_name})" if size_name else prod_name
        else:
            item = f"#{m.product_id}"
        created = m.created_at.replace(tzinfo=None) if m.created_at and m.created_at.tzinfo else m.created_at
        rows.append({
            "id": f"fin-{m.id}",
            "date": m.created_at.isoformat() if m.created_at else None,
            "kind": "Finished Goods",
            "item": item,
            "quantity": float(m.quantity or 0),
            "unit": "kg",
            "reason": m.notes,
            "_sort": (created, m.id),
        })
    rq = db.query(RawMaterialStockMovement).filter(
        RawMaterialStockMovement.movement_type == "adjustment"
    )
    if fstart:
        rq = rq.filter(RawMaterialStockMovement.created_at >= fstart)
    if tend:
        rq = rq.filter(RawMaterialStockMovement.created_at <= tend)
    for m in rq.all():
        item = m.raw_material.name if (m.raw_material and m.raw_material.name) else f"#{m.raw_material_id}"
        created = m.created_at.replace(tzinfo=None) if m.created_at and m.created_at.tzinfo else m.created_at
        rows.append({
            "id": f"raw-{m.id}",
            "date": m.created_at.isoformat() if m.created_at else None,
            "kind": "Raw Material",
            "item": item,
            "quantity": float(m.quantity or 0),
            "unit": m.unit or "",
            "reason": m.notes,
            "_sort": (created, m.id),
        })
    rows.sort(key=lambda r: (r["_sort"][0] or datetime.min, r["_sort"][1]), reverse=True)
    for r in rows:
        r.pop("_sort", None)
    return rows


@router.post("/stock-adjustments")
def create_stock_adjustment(payload: dict, request: Request, db: Session = Depends(get_db)):
    """Record a manual adjustment — finished goods (product+size) or raw material."""
    payload = payload or {}
    reason = payload.get("reason") or "Manual adjustment"

    if payload.get("kind") == "raw_material":
        rm_id = payload.get("raw_material_id")
        if not rm_id:
            raise HTTPException(status_code=400, detail="raw_material_id required")
        if payload.get("entry_unit") == "packets":
            raise HTTPException(status_code=400, detail="Packet counts apply to finished goods only")
        rm = db.query(RawMaterial).filter(RawMaterial.id == rm_id).first()
        if not rm:
            raise HTTPException(status_code=404, detail="Raw material not found")
        movement = RawMaterialStockMovement(
            raw_material_id=rm_id,
            movement_type="adjustment",
            quantity=payload.get("quantity", 0),
            unit=str(getattr(rm.unit, "value", rm.unit) or ""),
            notes=reason,
        )
        db.add(movement)
        # Keep the live current_stock in sync (production consumption already
        # does this; purchases/adjustments were the missing writers).
        rm.current_stock = (rm.current_stock or D("0")) + D(str(payload.get("quantity", 0)))
        _audit(db, request, "inventory", "manual_adjustment", record=movement, record_type="raw_material_stock_movement", new_values={"material": rm.name, "qty": payload.get("quantity"), "reason": reason})
        db.commit()
        return {"status": "recorded", "id": movement.id}

    product_id = payload.get("product_id")
    packaging_size_id = payload.get("packaging_size_id")
    qty = payload.get("quantity", payload.get("qty", 0))
    entry_unit = payload.get("entry_unit")
    if not product_id or not packaging_size_id:
        raise HTTPException(status_code=400, detail="product_id and packaging_size_id required")

    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")
    size = db.query(PackagingSize).filter(PackagingSize.id == packaging_size_id).first()
    if not size:
        raise HTTPException(status_code=404, detail="Packaging size not found")

    if entry_unit == "packets":
        # Packet entry: whole packets x the size's own weight, exact on the row
        try:
            float_qty = float(qty or 0)
        except (TypeError, ValueError):
            float_qty = 0.0
        if float_qty % 1:
            raise HTTPException(status_code=400, detail="Packets must be whole numbers")
        wkg = _ch_dec(size.weight_in_kg)
        if not wkg:
            raise HTTPException(status_code=400, detail="This size has no packet weight — enter kilograms instead")
        pkts = int(float_qty)
        qty_kg = pkts * wkg
        def _fmt(d):
            return format(D(d).normalize(), "f")
        conv = f"{_fmt(pkts)} pkt = {_fmt(qty_kg)} kg"
        notes = f"{conv}; {reason}" if reason else conv
    else:
        # kg/legacy entry: store the quantity exactly as sent
        qty_kg = _ch_dec(qty)
        pkts = 0
        notes = reason

    # Optional date the adjustment actually happened (for backdated entries).
    # Defaults to NULL; created_at always records when it was entered.
    movement_date = None
    movement_date_str = payload.get("movement_date")
    if movement_date_str:
        try:
            movement_date = datetime.fromisoformat(str(movement_date_str))
        except ValueError:
            movement_date = None

    movement = FinishedProductStockMovement(
        product_id=product_id,
        packaging_size_id=packaging_size_id,
        movement_type=FinishedProductMovementType.ADJUSTMENT,
        quantity=qty_kg,
        packets=pkts,
        movement_date=movement_date,
        notes=notes,
    )
    db.add(movement)
    _audit(db, request, "inventory", "manual_adjustment", record=movement, record_type="finished_product_stock_movement", new_values={"product": prod.name, "size": size.size_name, "qty": qty, "unit": entry_unit, "reason": reason})
    db.commit()
    return {"status": "recorded", "id": movement.id}


# Analysis routes
@router.get("/analysis/stock-sales")
def analysis_stock_sales(
    from_date: str | None = None,
    to_date: str | None = None,
    product_id: int | None = None,
    db: Session = Depends(get_db),
):
    """Stock vs sales analysis.

    Lists every active product x size (zero balances included) so the report is
    not blank when there are no transactions yet. Stock and sale are both
    computed in kg, then converted to packets via pack weight, so BAL =
    stock - sale is in consistent units (packets). Mirrors
    finished_stock_balance's unit handling.
    """
    from datetime import datetime
    from sqlalchemy import case, func

    # Columns: every distinct pack-size signature (name + pack weight), so a
    # common size shared by several products (e.g. "50g (0.05 kg)") is one
    # column instead of one column per product. Selecting it filters every
    # product that carries that size.
    def _size_sig(s):
        wkg = float(s.weight_in_kg or 0)
        return f"{s.size_name} ({wkg:g} kg)" if wkg else s.size_name

    sizes = (
        db.query(PackagingSize)
        .filter(PackagingSize.is_active == True)  # noqa: E712
        .order_by(PackagingSize.id)
        .all()
    )
    size_sig = {s.id: _size_sig(s) for s in sizes}
    sig_to_sizes = {}
    for s in sizes:
        sig_to_sizes.setdefault(size_sig[s.id], []).append(s.id)
    # Unique signatures, key == label == signature (deduped across products).
    columns = [{"key": sig, "label": sig} for sig in sig_to_sizes]
    size_map = {s.id: s for s in sizes}

    # Every active product, so products without any transaction still appear.
    products = {p.id: p for p in db.query(Product).filter(Product.is_active == True).all()}  # noqa: E712
    product_sigs = {}
    for s in sizes:
        product_sigs.setdefault(s.product_id, set()).add(size_sig[s.id])

    # Date filter applied to sales (challan date). Stock is the current balance.
    date_filters = [SalesChallan.is_archived == False]  # noqa: E712
    if from_date:
        date_filters.append(SalesChallan.challan_date >= datetime.fromisoformat(from_date).date())
    if to_date:
        date_filters.append(SalesChallan.challan_date <= datetime.fromisoformat(to_date).date())

    # Net stock kg per (product, signature): production/opening add, everything else removes.
    # Multiple sizes of a product sharing a signature are summed into one bucket.
    stock_by_size = {}
    for r in (
        db.query(
            FinishedProductStockMovement.product_id,
            FinishedProductStockMovement.packaging_size_id,
            func.sum(
                case(
                    (
                        FinishedProductStockMovement.movement_type.in_(
                            [
                                FinishedProductMovementType.PRODUCTION,
                                FinishedProductMovementType.OPENING,
                                FinishedProductMovementType.ADJUSTMENT,
                            ]
                        ),
                        FinishedProductStockMovement.quantity,
                    ),
                    else_=-FinishedProductStockMovement.quantity,
                )
            ).label("net_kg"),
        )
        .group_by(
            FinishedProductStockMovement.product_id,
            FinishedProductStockMovement.packaging_size_id,
        )
        .all()
    ):
        sig = size_sig.get(r.packaging_size_id)
        if sig is None:
            continue
        key = (r.product_id, sig)
        stock_by_size[key] = stock_by_size.get(key, 0.0) + float(r.net_kg or 0)

    # Sale kg per (product, signature) within the date range.
    sale_by_size = {}
    for r in (
        db.query(
            SalesChallanItem.product_id,
            SalesChallanItem.packaging_size_id,
            func.sum(SalesChallanItem.weight).label("sale_kg"),
        )
        .join(SalesChallan)
        .filter(*date_filters)
        .group_by(SalesChallanItem.product_id, SalesChallanItem.packaging_size_id)
        .all()
    ):
        sig = size_sig.get(r.packaging_size_id)
        if sig is None:
            continue
        key = (r.product_id, sig)
        sale_by_size[key] = sale_by_size.get(key, 0.0) + float(r.sale_kg or 0)

    rows = []
    for pid in sorted(products):
        if product_id and pid != product_id:
            continue
        prod = products[pid]
        buckets = {}
        total_ready_kg = 0.0
        activity = {sig for (p, sig) in list(stock_by_size.keys()) + list(sale_by_size.keys()) if p == pid}
        involved = activity | product_sigs.get(pid, set())
        for sig in involved:
            size_ids = sig_to_sizes.get(sig, [])
            # All sizes sharing a signature have the same pack weight (it's part
            # of the signature); take it from the first size.
            wkg = 0.0
            if size_ids:
                s0 = size_map.get(size_ids[0])
                wkg = float(s0.weight_in_kg or 0) if s0 else 0.0
            sk = stock_by_size.get((pid, sig), 0.0)
            sl = sale_by_size.get((pid, sig), 0.0)
            bal = sk - sl
            stock_pkts = (sk / wkg) if wkg else 0.0
            sale_pkts = (sl / wkg) if wkg else 0.0
            bal_pkts = (bal / wkg) if wkg else 0.0
            total_ready_kg += bal
            buckets[sig] = {
                "stock_packets": stock_pkts,
                "sale_packets": sale_pkts,
                "bal_packets": bal_pkts,
                "bal_kg": bal,
                "pack_weight_kg": wkg,
                "sizes": [],
            }
        rows.append(
            {
                "product_id": pid,
                "product_name": prod.name,
                "category": prod.category,
                "total_ready_kg": round(total_ready_kg, 3),
                "buckets": buckets,
            }
        )

    return {"columns": columns, "rows": rows}


@router.get("/analysis/transactions")
def analysis_transactions(
    product_id: str | None = None,
    bucket: str | None = None,
    size: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
):
    """Transaction drill-down for one product.

    Frontend (analysis.html drillDown, monthly-sales.html drillMonth) calls
    this with ?product_id=&bucket=sales|production|movements|all&size=&from_date=&to_date=
    and expects {product_name, sales, production, movements} where:

    sales:    {challan, date, customer, packets, weight_kg, amount}
    production: {number, date, target_kg, actual_kg, status}
    movements: {date, type, reference, quantity_kg}

    Buckets default to "all" when omitted. An empty product_id means "all products".
    size is an optional pack-size signature (e.g. "50g (0.05 kg)") that filters
    all three transaction lists to that size.
    """
    from datetime import datetime, time

    # product_id arrives as a query string; "" (frontend "all products") means None.
    pid = None
    if product_id and str(product_id).strip():
        try:
            pid = int(product_id)
        except (TypeError, ValueError):
            pid = None
    bucket = (bucket or "all").strip() or "all"

    # size arrives as a pack-size signature (e.g. "50g (0.05 kg)") from the
    # analysis page BAL cell. Resolve it to packaging_size ids so the drill
    # down shows only transactions for that size.
    size_ids: list[int] = []
    size_requested = bool(size and str(size).strip())
    if size_requested:
        want = str(size).strip()
        for s in db.query(PackagingSize).all():
            wkg = float(s.weight_in_kg or 0)
            sig = f"{s.size_name} ({wkg:g} kg)" if wkg else s.size_name
            if sig == want:
                size_ids.append(s.id)

    product = None
    product_name = None
    if pid:
        product = db.query(Product).filter(Product.id == pid).first()
        product_name = product.name if product else None

    def _parse(s):
        return datetime.fromisoformat(s).date() if s else None

    fdate = _parse(from_date)
    tdate = _parse(to_date)
    tdate_end = datetime.combine(tdate + timedelta(days=1), time.min) if tdate else None

    want_sales = bucket in (None, "all", "sales")
    want_production = bucket in (None, "all", "production")
    want_movements = bucket in (None, "all", "movements")

    sales = []
    if want_sales:
        q = (
            db.query(SalesChallan)
            .join(SalesChallanItem, SalesChallanItem.challan_id == SalesChallan.id)
            .filter(SalesChallan.is_archived == False)  # noqa: E712
        )
        if pid:
            q = q.filter(SalesChallanItem.product_id == pid)
        if fdate:
            q = q.filter(SalesChallan.challan_date >= fdate)
        if tdate_end:
            q = q.filter(SalesChallan.challan_date < tdate_end)
        if size_ids:
            q = q.filter(SalesChallanItem.packaging_size_id.in_(size_ids))
        elif size_requested:
            q = q.filter(false())
        for ch in q.all():
            prod_items = [
                it for it in (ch.items or [])
                if not pid or it.product_id == pid
            ]
            sales.append({
                "challan": ch.challan_number,
                "date": ch.challan_date.isoformat() if ch.challan_date else None,
                "customer": ch.customer.name if ch.customer else None,
                "packets": sum(float(it.quantity or 0) for it in prod_items),
                "weight_kg": sum(float(it.weight or 0) for it in prod_items),
                "amount": sum(float(it.amount or 0) for it in prod_items),
            })

    production = []
    if want_production:
        q = db.query(ProductionEntry).filter(ProductionEntry.is_archived == False)  # noqa: E712
        if pid:
            q = q.filter(ProductionEntry.product_id == pid)
        if fdate:
            q = q.filter(ProductionEntry.production_date >= fdate)
        if tdate_end:
            q = q.filter(ProductionEntry.production_date < tdate_end)
        if size_ids:
            q = q.filter(ProductionEntry.packaging_size_id.in_(size_ids))
        elif size_requested:
            q = q.filter(false())
        for e in q.all():
            production.append({
                "number": e.production_number,
                "date": e.production_date.isoformat() if e.production_date else None,
                "target_kg": float(e.target_quantity or 0),
                "actual_kg": float(e.actual_output or 0),
                "status": e.status.value if e.status else "",
            })

    movements = []
    if want_movements:
        q = db.query(FinishedProductStockMovement)
        if pid:
            q = q.filter(FinishedProductStockMovement.product_id == pid)
        if fdate:
            q = q.filter(FinishedProductStockMovement.movement_date >= fdate)
        if tdate_end:
            q = q.filter(FinishedProductStockMovement.movement_date < tdate_end)
        if size_ids:
            q = q.filter(FinishedProductStockMovement.packaging_size_id.in_(size_ids))
        elif size_requested:
            q = q.filter(false())
        for m in q.all():
            movements.append({
                "date": (m.movement_date or m.created_at).isoformat(),
                "type": m.movement_type.value if m.movement_type else "",
                "reference": (
                    f"{m.reference_type} #{m.reference_id}"
                    if m.reference_type and m.reference_id else ""
                ),
                "quantity_kg": float(m.quantity or 0),
            })

    sales.sort(key=lambda x: x["date"] or "", reverse=True)
    production.sort(key=lambda x: x["date"] or "", reverse=True)
    movements.sort(key=lambda x: x["date"] or "", reverse=True)

    return {
        "product_name": product_name,
        "sales": sales,
        "production": production,
        "movements": movements,
    }


@router.get("/analysis/export")
def analysis_export(
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
):
    """Export all transactions as CSV."""
    from datetime import datetime, timedelta
    from backend.app.models import PurchaseInvoice, SalesChallan, ProductionEntry

    rows = []

    q = db.query(PurchaseInvoice).filter(PurchaseInvoice.is_archived == False)  # noqa: E712
    if from_date:
        q = q.filter(PurchaseInvoice.invoice_date >= datetime.fromisoformat(from_date).date())
    if to_date:
        q = q.filter(PurchaseInvoice.invoice_date <= datetime.fromisoformat(to_date).date())
    for inv in q.all():
        rows.append(["Purchase", inv.invoice_number, inv.invoice_date, inv.supplier.name if inv.supplier else "", float(inv.total_amount or 0)])

    q = db.query(SalesChallan).filter(SalesChallan.is_archived == False)  # noqa: E712
    if from_date:
        q = q.filter(SalesChallan.challan_date >= datetime.fromisoformat(from_date).date())
    if to_date:
        q = q.filter(SalesChallan.challan_date <= datetime.fromisoformat(to_date).date())
    for ch in q.all():
        rows.append(["Sale", ch.challan_number, ch.challan_date, ch.customer.name if ch.customer else "", float(ch.total_price or 0)])

    q = db.query(ProductionEntry).filter(ProductionEntry.is_archived == False)  # noqa: E712
    if from_date:
        q = q.filter(ProductionEntry.created_at >= datetime.fromisoformat(from_date))
    if to_date:
        q = q.filter(ProductionEntry.created_at <= datetime.fromisoformat(to_date) + timedelta(days=1))
    for e in q.all():
        rows.append(["Production", e.production_number, e.created_at.date() if e.created_at else "", e.product.name if e.product else "", 0])

    # Return as text/csv
    from fastapi.responses import PlainTextResponse
    import csv
    import io
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Type", "Number", "Date", "Party", "Amount"])
    writer.writerows(rows)
    return PlainTextResponse(output.getvalue(), media_type="text/csv")


@router.get("/analysis/monthly-sales")
def monthly_sales_analysis(
    fy: int | None = None,
    year: int | None = None,
    db: Session = Depends(get_db),
):
    """Monthly sales grouped by financial year (Apr-Mar) or calendar year.

    Frontend sends either ``?fy=YYYY`` (FY start year) or ``?year=YYYY``
    (calendar year). Returns {fy_start, fy_end, products, product_ids, months}
    where each month has {key, label, month_total_amount, month_total_weight,
    products: {name: {amount, weight}}}.
    """
    now = _ist_wall()
    cur_year = now.year

    if fy is not None:
        fy_start = fy
        month_pairs = [((m if m <= 12 else m - 12), fy_start if m <= 12 else fy_start + 1) for m in range(4, 16)]
    elif year is not None:
        fy_start = year
        month_pairs = [(m, year) for m in range(1, 13)]
    else:
        fy_start = cur_year if now.month >= 4 else cur_year - 1
        month_pairs = [((m if m <= 12 else m - 12), fy_start if m <= 12 else fy_start + 1) for m in range(4, 16)]
    fy_end = fy_start + 1

    # All active products (so zero-sale products still appear as columns).
    products = (
        db.query(Product)
        .filter(Product.is_active == True)  # noqa: E712
        .order_by(Product.name)
        .all()
    )
    product_names = [p.name for p in products]
    product_ids = {p.name: p.id for p in products}

    months = []
    for month, y in month_pairs:
        month_start = date(y, month, 1)
        next_month_start = date(y, month, 1) + timedelta(days=32)
        next_month_start = date(next_month_start.year, next_month_start.month, 1)

        challans = db.query(SalesChallan).filter(
            SalesChallan.challan_date >= month_start,
            SalesChallan.challan_date < next_month_start,
            SalesChallan.is_archived == False,  # noqa: E712
        ).all()

        # Per-product aggregation for this month.
        prod_data = {}  # name -> {amount, weight}
        month_total_amount = 0.0
        month_total_weight = 0.0
        for ch in challans:
            for item in ch.items:
                name = item.product_name or ""
                amount = float(item.amount or 0)
                weight = float(item.weight or 0)
                slot = prod_data.setdefault(name, {"amount": 0.0, "weight": 0.0})
                slot["amount"] += amount
                slot["weight"] += weight
                month_total_amount += amount
                month_total_weight += weight

        months.append({
            "month": month,
            "year": y,
            "key": f"{y}-{month:02d}",
            "label": f"{month:02d}/{y}",
            "month_total_amount": round(month_total_amount, 2),
            "month_total_weight": round(month_total_weight, 3),
            "products": prod_data,
        })

    return {
        "fy_start": fy_start,
        "fy_end": fy_end,
        "products": product_names,
        "product_ids": product_ids,
        "months": months,
    }


@router.get("/analysis/monthly-export")
def monthly_sales_export(
    fy_start: int | None = None,
    fy_end: int | None = None,
    fy: int | None = None,
    year: int | None = None,
    db: Session = Depends(get_db),
):
    """Export monthly sales as CSV."""
    from backend.app.models import SalesChallan
    from datetime import date, timedelta

    now = _ist_wall()
    if fy is not None:
        fy_start = fy
    elif year is not None:
        fy_start = year
    if not fy_start:
        fy_start = now.year if now.month >= 4 else now.year - 1
    if not fy_end:
        fy_end = fy_start + 1

    rows = []
    for m in range(4, 16):
        month = m if m <= 12 else m - 12
        year = fy_start if m <= 12 else fy_start + 1
        month_start = date(year, month, 1)
        month_end = date(year, month, 1) + timedelta(days=32)
        month_end = date(month_end.year, month_end.month, 1) - timedelta(days=1)

        challans = db.query(SalesChallan).filter(
            SalesChallan.challan_date >= month_start,
            SalesChallan.challan_date <= month_end,
            SalesChallan.is_archived == False,  # noqa: E712
        ).all()

        total_qty = 0
        total_amount = 0
        for ch in challans:
            for item in ch.items:
                total_qty += float(item.quantity or 0)
                total_amount += float(item.amount or 0)

        rows.append([f"{month:02d}/{year}", total_qty, total_amount])

    from fastapi.responses import PlainTextResponse
    import csv
    import io
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Month", "Quantity", "Amount"])
    writer.writerows(rows)
    return PlainTextResponse(output.getvalue(), media_type="text/csv")


def _invoice_to_dict(inv: SalesInvoice, db: Session = None) -> dict:
    """Convert a SalesInvoice ORM row to the dict that render_invoice_pdf
    and the invoice print view expect."""
    company = {}
    if db is not None:
        from backend.app.services.challan_snapshot import company_profile as _cp
        company = _cp(db)
    cust = inv.customer
    items = []
    for it in (inv.items or []):
        items.append({
            "product_name": it.product_name or "",
            "size_name": it.size_name or "",
            "hsn_code": it.hsn_code or "",
            "quantity": float(it.quantity or 0),
            "weight": float(it.weight or 0),
            "rate_per_kg": float(it.rate_per_kg or 0),
            "amount": float(it.amount or 0),
            "taxable_value": float(it.taxable_value or 0),
            "gst_rate": float(it.gst_rate or 0),
            "cgst": float(it.cgst or 0),
            "sgst": float(it.sgst or 0),
            "igst": float(it.igst or 0),
        })
    return {
        "invoice_number": inv.invoice_number or "",
        "invoice_date": inv.invoice_date.isoformat() if inv.invoice_date else None,
        "challan_number": inv.challan.challan_number if inv.challan else "",
        "company_name": inv.company_name or company.get("name", ""),
        "company_address": inv.company_address or company.get("address", ""),
        "company_phone": inv.company_phone or company.get("phone", ""),
        "company_email": inv.company_email or company.get("email", ""),
        "company_gstin": inv.company_gstin or company.get("gstin", ""),
        "cust_company_name": inv.cust_company_name or (cust.company_name if cust else ""),
        "cust_address": inv.cust_address or (cust.address if cust else ""),
        "cust_gst_no": inv.cust_gst_no or (cust.gst_no if cust else ""),
        "cust_contact_number": inv.cust_contact_number or (cust.contact_number if cust else ""),
        "customer_email": cust.email if cust else "",
        "customer_name": cust.name if cust else "",
        "intra_state": bool(inv.intra_state),
        "place_of_supply": inv.place_of_supply or "",
        "items": items,
        "taxable_value": float(inv.taxable_value or 0),
        "cgst": float(inv.cgst or 0),
        "sgst": float(inv.sgst or 0),
        "igst": float(inv.igst or 0),
        "grand_total": float(inv.grand_total or 0),
        "total_in_words": amount_in_words(inv.grand_total or 0),
        "company_terms": inv.company_terms or company.get("terms", ""),
        "footer_body": _invoice_footer_body(db, inv),
    }


def _invoice_footer_body(db, inv) -> str:
    """The chosen print footer's body for this invoice, frozen at creation."""
    if db is None or not inv.footer_id:
        return ""
    f = db.query(PrintFooter).filter(PrintFooter.id == inv.footer_id).first()
    return f.body or "" if f else ""


@router.post("/invoices/{inv_id}/email")
def send_invoice_email(inv_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Email a sales invoice PDF to the customer.

    Defaults to the customer's email; explicit addresses are validated
    through the same recipient rules as _send_email. The PDF bytes go out
    as a real attachment with the invoice number in the filename.
    """
    inv = db.query(SalesInvoice).filter(SalesInvoice.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")

    to_email = (payload or {}).get("to") or ""
    if not to_email:
        cust = db.query(Customer).filter(Customer.id == inv.customer_id).first()
        to_email = cust.email if cust else ""
    if not to_email:
        raise HTTPException(status_code=400, detail="No email address on customer or request")

    # Validate addresses using the same rule as _send_email
    parts = [p.strip() for p in re.split(r"[;,]", to_email) if p.strip()]
    for addr in parts:
        if "@" not in addr or "." not in addr.split("@")[-1]:
            raise HTTPException(status_code=400, detail=f"Bad email address: {addr}")

    inv_dict = _invoice_to_dict(inv, db)
    pdf_bytes = render_invoice_pdf(inv_dict, logo_path=inv_dict.get("logo_path"))

    from backend.app.models import ApplicationSetting
    from email.mime.application import MIMEApplication
    from email.mime.multipart import MIMEMultipart

    def _get(key, default=None):
        row = db.query(ApplicationSetting).filter(ApplicationSetting.key == key).first()
        return row.value if row else default

    host = _get("email.smtp_host")
    if not host:
        raise HTTPException(status_code=400, detail="SMTP host not configured")
    username = _get("email.username")
    password = _get("email.password")
    port = int(_get("email.smtp_port", "587") or 587)
    use_tls = str(_get("email.use_tls", "true")).lower() != "false"
    from_addr = _get("email.from_addr", username or "")

    import smtplib
    from email.mime.text import MIMEText

    msg = MIMEMultipart()
    msg["Subject"] = f"Invoice {inv.invoice_number}"
    msg["From"] = from_addr
    msg["To"] = ", ".join(parts)
    msg.attach(MIMEText(f"Please find attached invoice {inv.invoice_number}."))
    part = MIMEApplication(pdf_bytes, _subtype="pdf")
    part.add_header("Content-Disposition", "attachment",
                    filename=f"{inv.invoice_number}.pdf")
    msg.attach(part)

    with smtplib.SMTP(host, port) as server:
        if use_tls:
            server.starttls()
        if username and password:
            server.login(username, password)
        server.sendmail(from_addr, parts, msg.as_string())

    return {"to": parts, "invoice_id": inv_id, "invoice_number": inv.invoice_number}


@router.get("/invoices/{inv_id}/pdf")
def download_invoice_pdf(inv_id: int, db: Session = Depends(get_db)):
    """Download a sales invoice as PDF."""
    inv = db.query(SalesInvoice).filter(SalesInvoice.id == inv_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    inv_dict = _invoice_to_dict(inv, db)
    pdf_bytes = render_invoice_pdf(inv_dict, logo_path=inv_dict.get("logo_path"))
    import io
    from fastapi.responses import StreamingResponse
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{inv.invoice_number}.pdf"'},
    )