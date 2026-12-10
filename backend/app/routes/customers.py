"""Customer routes"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.core.database import get_db, _ist_wall
from backend.app.models import Customer, CustomerPayment, SalesChallan
from backend.app.schemas import CustomerCreate, CustomerSchema, CustomerUpdate
from backend.app.core.shared import (
    _audit,
    _change_reason,
    _current_user,
    _reject_if_archived,
    _archive_record,
    _restore_record,
    _request_user_and_role,
)

router = APIRouter()


@router.get("/customers", response_model=list[CustomerSchema])
def list_customers(db: Session = Depends(get_db)):
    customers = db.query(Customer).filter(Customer.is_active == True).order_by(Customer.name).all()  # noqa: E712
    # Outstanding = sum of unpaid challan balances (what customers owe us).
    # The stored outstanding_balance column is only set via Excel import; compute live
    # from challan balances so the main table always shows accurate dues.
    from backend.app.services import challan_snapshot as _snap
    balances = _snap.all_challan_balances(db)
    for c in customers:
        out = 0.0
        for ch in c.challans:
            if ch.is_archived or (ch.status and str(ch.status).upper() == "DRAFT"):
                continue
            bal = balances.get(ch.id, 0)
            if bal > 0:
                out += float(bal)
        c.outstanding_balance = out
    return customers


@router.post("/customers", response_model=CustomerSchema)
def create_customer(customer: CustomerCreate, request: Request, db: Session = Depends(get_db)):
    exists = db.query(Customer).filter(Customer.name == customer.name).first()
    if exists:
        raise HTTPException(status_code=400, detail="Customer with this name already exists")
    last = db.query(Customer).order_by(Customer.id.desc()).first()
    customer_id = f"C-{(last.id + 1) if last else 1:04d}"
    c = Customer(
        customer_id=customer_id,
        name=customer.name,
        company_name=customer.company_name,
        gst_no=customer.gst_no,
        pan_no=customer.pan_no,
        contact_number=customer.contact_number,
        contact_number_2=customer.contact_number_2,
        email=customer.email,
        address=customer.address,
        account_no=customer.account_no,
        ifsc_code=customer.ifsc_code,
        bank_detail=customer.bank_detail,
        cash=customer.cash,
        notes=customer.notes,
        opening_balance=customer.opening_balance,
    )
    db.add(c)
    _audit(db, request, "customers", "create", record=c, record_type="customer", new_values={"name": c.name, "contact_number": c.contact_number})
    db.commit()
    db.refresh(c)
    return c


@router.get("/customers/{customer_id}", response_model=CustomerSchema)
def get_customer(customer_id: int, db: Session = Depends(get_db)):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    return c


@router.get("/customers/{customer_id}/statement")
def customer_statement(customer_id: int, db: Session = Depends(get_db)):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    # Non-archived, non-draft challans only (drafts are not open dues).
    challans = (
        db.query(SalesChallan)
        .filter(
            SalesChallan.customer_id == customer_id,
            SalesChallan.is_archived == False,  # noqa: E712
            SalesChallan.status != "DRAFT",
        )
        .all()
    )
    from backend.app.services import challan_snapshot as _snap
    balances = _snap.all_challan_balances(db)
    now = _ist_wall()
    challan_rows = []
    d30 = d60 = over60 = 0
    total_outstanding = 0.0
    for ch in challans:
        bal = balances.get(ch.id, 0)
        if bal <= 0:
            continue
        outstanding = float(bal)
        total_outstanding += outstanding
        cd = ch.challan_date
        cd_date = cd.date() if hasattr(cd, "date") else cd
        age_days = (now.date() - cd_date).days if cd_date else 0
        if age_days > 60:
            over60 += 1
        elif age_days > 30:
            d60 += 1
        else:
            d30 += 1
        challan_rows.append({
            "id": ch.id,
            "challan_number": ch.challan_number,
            "date": cd.isoformat() if cd else None,
            "age_days": age_days,
            "outstanding": outstanding,
            "total_amount": float(ch.total_price or 0),
        })
    challan_rows.sort(key=lambda x: x["age_days"], reverse=True)
    return {
        "customer_name": c.name,
        "contact_number": c.contact_number or "",
        "challans": challan_rows,
        "total_outstanding": total_outstanding,
        "aging": {"d30": d30, "d60": d60, "over60": over60},
    }


@router.put("/customers/{customer_id}", response_model=CustomerSchema)
def update_customer(customer_id: int, update: CustomerUpdate, request: Request, db: Session = Depends(get_db)):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    _reject_if_archived(c, "customer")
    reason = ""
    old = {"name": c.name, "contact_number": c.contact_number, "address": c.address, "gst_no": c.gst_no, "email": c.email}
    data = update.dict(exclude_unset=True)
    for field, value in data.items():
        if value is not None:
            setattr(c, field, value)
    _audit(db, request, "customers", "update", record=c, record_type="customer", old_values=old, new_values={"name": c.name, "contact_number": c.contact_number, "address": c.address, "gst_no": c.gst_no, "email": c.email}, notes=reason)
    db.commit()
    db.refresh(c)
    return c


@router.delete("/customers/{customer_id}")
def delete_customer(customer_id: int, request: Request, db: Session = Depends(get_db)):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    reason = ""
    if not _archive_record(db, request, c, "customers", "customer"):
        raise HTTPException(status_code=409, detail="Customer already archived")
    c.is_active = False
    _audit(db, request, "customers", "archive", record=c, record_type="customer", old_values={"is_active": True, "is_archived": False}, new_values={"is_active": False, "is_archived": True}, notes=reason)
    db.commit()
    return {"status": "archived", "id": customer_id}


@router.post("/customers/{customer_id}/restore")
def restore_customer(customer_id: int, request: Request, db: Session = Depends(get_db)):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    reason = ""
    if not _restore_record(db, request, c, "customers", "customer"):
        raise HTTPException(status_code=409, detail="Customer is not archived")
    c.is_active = True
    _audit(db, request, "customers", "restore", record=c, record_type="customer", old_values={"is_archived": True}, new_values={"is_archived": False, "is_active": True}, notes=reason)
    db.commit()
    return {"status": "restored", "id": customer_id}


# Cash movements
@router.post("/customers/{customer_id}/cash")
def customer_cash_movements(customer_id: int, db: Session = Depends(get_db)):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    from backend.app.models import CashMovement
    movements = db.query(CashMovement).filter(CashMovement.party_type == "customer", CashMovement.party_id == customer_id).order_by(CashMovement.id.desc()).all()
    return [{"id": m.id, "date": m.movement_date.isoformat() if m.movement_date else None, "type": m.movement_type, "amount": float(m.amount or 0), "note": m.note, "voided": m.voided} for m in movements]


@router.post("/customers/{customer_id}/cash")
def add_customer_cash(customer_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    from backend.app.models import CashMovement
    m = CashMovement(party_type="customer", party_id=customer_id, date=payload.get("date"), type=payload.get("type"), amount=payload.get("amount"), note=payload.get("note"))
    db.add(m)
    _audit(db, request, "customers", "cash_create", record=m, record_type="cash_movement", new_values={"party": c.name, "type": m.movement_type, "amount": float(m.amount or 0)})
    db.commit()
    db.refresh(m)
    return {"id": m.id, "status": "created"}


@router.post("/customers/{customer_id}/cash/{movement_id}/void")
def void_customer_cash(customer_id: int, movement_id: int, request: Request, db: Session = Depends(get_db)):
    from backend.app.models import CashMovement
    m = db.query(CashMovement).filter(CashMovement.id == movement_id, CashMovement.party_type == "customer", CashMovement.party_id == customer_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Movement not found")
    if m.voided:
        raise HTTPException(status_code=409, detail="Already voided")
    m.voided = True
    m.voided_at = _ist_wall()
    reason = _change_reason(request)
    _audit(db, request, "customers", "cash_void", record=m, record_type="cash_movement", old_values={"voided": False}, new_values={"voided": True}, notes=reason)
    db.commit()
    return {"status": "voided", "id": movement_id}