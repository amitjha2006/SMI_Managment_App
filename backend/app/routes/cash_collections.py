"""Cash collection routes - daily cash collections, editor-guarded money endpoint."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models import CashCollection
from backend.app.schemas import (
    CashCollectionCreate,
    CashCollectionSchema,
)
from backend.app.core.shared import (
    _audit,
    _change_reason,
    _ist_wall,
    _archive_record,
    _reject_if_archived,
)

router = APIRouter()


@router.get("/cash-collections", response_model=list[CashCollectionSchema])
def list_cash_collections(
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
):
    from datetime import datetime

    q = db.query(CashCollection).filter(CashCollection.is_archived == False)  # noqa: E712
    if from_date:
        q = q.filter(CashCollection.date >= datetime.fromisoformat(from_date))
    if to_date:
        q = q.filter(CashCollection.date <= datetime.fromisoformat(to_date))
    return q.order_by(CashCollection.date.desc(), CashCollection.id.desc()).all()


@router.post("/cash-collections", response_model=CashCollectionSchema)
def create_cash_collection(payload: dict, request: Request, db: Session = Depends(get_db)):
    """Create a cash collection. Money endpoint: editor claim + change reason required."""
    reason = _change_reason(request, payload)
    if not reason:
        raise HTTPException(status_code=400, detail="change reason required")

    date_str = (payload or {}).get("date")
    amount = (payload or {}).get("amount")
    mode = (payload or {}).get("mode")
    collector_name = (payload or {}).get("collector_name")

    if not date_str or amount is None or not mode or not collector_name:
        raise HTTPException(status_code=400, detail="date, amount, mode, collector_name required")

    cc = CashCollection(
        date=datetime.fromisoformat(date_str),
        amount=amount,
        mode=mode,
        collector_name=collector_name,
        payer_name=(payload or {}).get("payer_name"),
        notes=(payload or {}).get("notes"),
    )
    db.add(cc)
    _audit(db, request, "cash_collections", "create", record=cc, record_type="cash_collection",
           new_values={"date": date_str, "amount": float(amount), "mode": mode, "collector_name": collector_name})
    db.commit()
    db.refresh(cc)
    return cc


@router.get("/cash-collections/{cc_id}", response_model=CashCollectionSchema)
def get_cash_collection(cc_id: int, db: Session = Depends(get_db)):
    cc = db.query(CashCollection).filter(CashCollection.id == cc_id).first()
    if not cc:
        raise HTTPException(status_code=404, detail="Cash collection not found")
    return cc


@router.put("/cash-collections/{cc_id}", response_model=CashCollectionSchema)
def update_cash_collection(cc_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Update a cash collection. Money endpoint: editor claim + change reason required."""
    reason = _change_reason(request, payload)
    if not reason:
        raise HTTPException(status_code=400, detail="change reason required")

    cc = db.query(CashCollection).filter(CashCollection.id == cc_id).first()
    if not cc:
        raise HTTPException(status_code=404, detail="Cash collection not found")
    _reject_if_archived(cc, "cash collection")

    data = payload or {}
    if "date" in data and data["date"]:
        cc.date = datetime.fromisoformat(data["date"])
    if "amount" in data and data["amount"] is not None:
        cc.amount = data["amount"]
    if "mode" in data:
        cc.mode = data["mode"]
    if "collector_name" in data:
        cc.collector_name = data["collector_name"]
    if "payer_name" in data:
        cc.payer_name = data["payer_name"]
    if "notes" in data:
        cc.notes = data["notes"]
    cc.updated_at = _ist_wall()

    _audit(db, request, "cash_collections", "update", record=cc, record_type="cash_collection",
           new_values={"id": cc_id})
    db.commit()
    db.refresh(cc)
    return cc


@router.delete("/cash-collections/{cc_id}")
def archive_cash_collection(cc_id: int, request: Request, db: Session = Depends(get_db)):
    """Archive (soft-delete) a cash collection. Money endpoint: editor claim + change reason required."""
    reason = _change_reason(request)
    if not reason:
        raise HTTPException(status_code=400, detail="change reason required")

    cc = db.query(CashCollection).filter(CashCollection.id == cc_id).first()
    if not cc:
        raise HTTPException(status_code=404, detail="Cash collection not found")
    if not _archive_record(db, request, cc, "cash_collections", "cash_collection"):
        raise HTTPException(status_code=409, detail="Cash collection already archived")
    _audit(db, request, "cash_collections", "archive", record=cc, record_type="cash_collection",
           old_values={"is_archived": False}, new_values={"is_archived": True}, notes=reason)
    db.commit()
    return {"status": "archived", "id": cc_id}


@router.post("/cash-collections/{cc_id}/restore")
def restore_cash_collection(cc_id: int, request: Request, db: Session = Depends(get_db)):
    """Restore an archived cash collection. Money endpoint: editor claim + change reason required."""
    reason = _change_reason(request)
    if not reason:
        raise HTTPException(status_code=400, detail="change reason required")

    cc = db.query(CashCollection).filter(CashCollection.id == cc_id).first()
    if not cc:
        raise HTTPException(status_code=404, detail="Cash collection not found")

    from backend.app.core.shared import _restore_record
    if not _restore_record(db, request, cc, "cash_collections", "cash_collection"):
        raise HTTPException(status_code=409, detail="Cash collection is not archived")
    _audit(db, request, "cash_collections", "restore", record=cc, record_type="cash_collection",
           old_values={"is_archived": True}, new_values={"is_archived": False}, notes=reason)
    db.commit()
    return {"status": "restored", "id": cc_id}
