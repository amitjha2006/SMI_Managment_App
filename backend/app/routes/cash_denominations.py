"""Cash denomination routes - per-day note denomination tracking, editor-guarded money endpoint."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models import CashCollection, CashDenomination
from backend.app.schemas import (
    CashDenominationCreate,
    CashDenominationSchema,
)
from backend.app.core.shared import (
    _audit,
    _change_reason,
    _ist_wall,
    _archive_record,
    _reject_if_archived,
)

router = APIRouter()

_VALID_DENOMINATIONS = {500, 200, 100, 50, 20, 10, 5, 1000, 2000}


def _amount_for(denomination: int, count: int) -> int:
    return denomination * count


@router.get("/cash-denominations", response_model=list[CashDenominationSchema])
def list_cash_denominations(
    date: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    include_archived: bool = False,
    db: Session = Depends(get_db),
):
    q = db.query(CashDenomination)
    if not include_archived:
        q = q.filter(CashDenomination.is_archived == False)  # noqa: E712
    if date:
        q = q.filter(CashDenomination.date == datetime.fromisoformat(date))
    if from_date:
        q = q.filter(CashDenomination.date >= datetime.fromisoformat(from_date))
    if to_date:
        q = q.filter(CashDenomination.date <= datetime.fromisoformat(to_date))
    rows = q.order_by(CashDenomination.date.desc(), CashDenomination.sequence.desc(), CashDenomination.id.desc()).all()
    # amount is server-computed: count × denomination
    for r in rows:
        r.amount = _amount_for(r.denomination, r.count)
    return rows


@router.post("/cash-denominations", response_model=CashDenominationSchema)
def create_cash_denomination(payload: dict, request: Request, db: Session = Depends(get_db)):
    """Create a denomination row. Money endpoint: editor claim + change reason required."""
    reason = _change_reason(request, payload)
    if not reason:
        raise HTTPException(status_code=400, detail="change reason required")

    date_str = (payload or {}).get("date")
    denomination = (payload or {}).get("denomination")
    count = (payload or {}).get("count")

    if not date_str:
        raise HTTPException(status_code=400, detail="date required")
    if denomination not in _VALID_DENOMINATIONS:
        raise HTTPException(status_code=400, detail="denomination must be one of 500/200/100/50/20/10/5")
    if count is None or count < 0:
        raise HTTPException(status_code=400, detail="count must be >= 0")

    collection_id = (payload or {}).get("collection_id")
    if collection_id is not None:
        cc = db.query(CashCollection).filter(CashCollection.id == collection_id).first()
        if not cc:
            raise HTTPException(status_code=404, detail="Cash collection not found")
        if cc.is_archived:
            raise HTTPException(status_code=409, detail="Cannot link denomination to an archived collection")

    row = CashDenomination(
        date=datetime.fromisoformat(date_str),
        denomination=denomination,
        count=count,
        amount=_amount_for(denomination, count),
        collection_id=collection_id,
        notes=(payload or {}).get("notes"),
        payer_name=(payload or {}).get("payer_name"),
        online_amount=(payload or {}).get("online_amount") or 0,
    )
    db.add(row)
    _audit(db, request, "cash_denominations", "create", record=row, record_type="cash_denomination",
           new_values={"date": date_str, "denomination": denomination, "count": count, "collection_id": collection_id})
    db.commit()
    db.refresh(row)
    row.amount = _amount_for(row.denomination, row.count)
    return row


@router.post("/cash-denominations/bulk", response_model=list[CashDenominationSchema])
def create_cash_denominations_bulk(payload: dict, request: Request, db: Session = Depends(get_db)):
    """Create multiple denomination rows for one date in a single transaction.
    Money endpoint: editor claim required; change reason optional."""
    date_str = (payload or {}).get("date")
    rows = (payload or {}).get("rows")
    collection_id = (payload or {}).get("collection_id")
    notes = (payload or {}).get("notes")
    payer_name = (payload or {}).get("payer_name")

    if not date_str:
        raise HTTPException(status_code=400, detail="date required")
    if not isinstance(rows, list) or not rows:
        raise HTTPException(status_code=400, detail="rows must be a non-empty list")

    created = []
    for entry in rows:
        denomination = entry.get("denomination") if isinstance(entry, dict) else None
        count = entry.get("count") if isinstance(entry, dict) else None
        entry_online = entry.get("online_amount") if isinstance(entry, dict) else None
        online_amount = entry_online if entry_online is not None else 0
        entry_sequence = entry.get("sequence") if isinstance(entry, dict) else None
        sequence = entry_sequence if entry_sequence is not None else 1
        if denomination not in _VALID_DENOMINATIONS:
            raise HTTPException(status_code=400, detail="denomination must be one of 500/200/100/50/20/10/5")
        if count is None or count < 0:
            raise HTTPException(status_code=400, detail="count must be >= 0")
        if online_amount < 0:
            raise HTTPException(status_code=400, detail="online_amount must be >= 0")

        cid = collection_id
        if cid is not None:
            cc = db.query(CashCollection).filter(CashCollection.id == cid).first()
            if not cc:
                raise HTTPException(status_code=404, detail="Cash collection not found")
            if cc.is_archived:
                raise HTTPException(status_code=409, detail="Cannot link denomination to an archived collection")

        row = CashDenomination(
            date=datetime.fromisoformat(date_str),
            denomination=denomination,
            count=count,
            amount=_amount_for(denomination, count),
            collection_id=cid,
            notes=notes,
            payer_name=payer_name,
            online_amount=online_amount,
            sequence=sequence,
        )
        db.add(row)
        created.append(row)

    _audit(db, request, "cash_denominations", "create_bulk", record=None, record_type="cash_denomination",
           new_values={"date": date_str, "row_count": len(created), "collection_id": collection_id})
    db.commit()
    for row in created:
        db.refresh(row)
        row.amount = _amount_for(row.denomination, row.count)
    return created


@router.get("/cash-denominations/{row_id}", response_model=CashDenominationSchema)
def get_cash_denomination(row_id: int, db: Session = Depends(get_db)):
    row = db.query(CashDenomination).filter(CashDenomination.id == row_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Denomination row not found")
    row.amount = _amount_for(row.denomination, row.count)
    return row


@router.put("/cash-denominations/{row_id}", response_model=CashDenominationSchema)
def update_cash_denomination(row_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    """Update a denomination row. Money endpoint: editor claim + change reason required."""
    reason = _change_reason(request, payload)
    if not reason:
        raise HTTPException(status_code=400, detail="change reason required")

    row = db.query(CashDenomination).filter(CashDenomination.id == row_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Denomination row not found")
    _reject_if_archived(row, "denomination row")

    data = payload or {}
    if "date" in data and data["date"]:
        row.date = datetime.fromisoformat(data["date"])
    if "denomination" in data:
        if data["denomination"] not in _VALID_DENOMINATIONS:
            raise HTTPException(status_code=400, detail="denomination must be one of 500/200/100/50/20/10/5")
        row.denomination = data["denomination"]
    if "count" in data:
        if data["count"] is None or data["count"] < 0:
            raise HTTPException(status_code=400, detail="count must be >= 0")
        row.count = data["count"]
    row.amount = _amount_for(row.denomination, row.count)
    if "collection_id" in data:
        cid = data["collection_id"]
        if cid is not None:
            cc = db.query(CashCollection).filter(CashCollection.id == cid).first()
            if not cc:
                raise HTTPException(status_code=404, detail="Cash collection not found")
            if cc.is_archived:
                raise HTTPException(status_code=409, detail="Cannot link denomination to an archived collection")
        row.collection_id = cid
    if "notes" in data:
        row.notes = data["notes"]
    if "payer_name" in data:
        row.payer_name = data["payer_name"]
    if "online_amount" in data:
        row.online_amount = data["online_amount"] or 0
    row.updated_at = _ist_wall()

    _audit(db, request, "cash_denominations", "update", record=row, record_type="cash_denomination",
           new_values={"id": row_id})
    db.commit()
    db.refresh(row)
    row.amount = _amount_for(row.denomination, row.count)
    return row


@router.delete("/cash-denominations/{row_id}")
def archive_cash_denomination(row_id: int, request: Request, db: Session = Depends(get_db)):
    """Archive (soft-delete) a denomination row. Money endpoint: editor claim + change reason required."""
    reason = _change_reason(request)
    if not reason:
        raise HTTPException(status_code=400, detail="change reason required")

    row = db.query(CashDenomination).filter(CashDenomination.id == row_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Denomination row not found")
    if not _archive_record(db, request, row, "cash_denominations", "cash_denomination"):
        raise HTTPException(status_code=409, detail="Denomination row already archived")
    _audit(db, request, "cash_denominations", "archive", record=row, record_type="cash_denomination",
           old_values={"is_archived": False}, new_values={"is_archived": True}, notes=reason)
    db.commit()
    return {"status": "archived", "id": row_id}


@router.post("/cash-denominations/{row_id}/restore")
def restore_cash_denomination(row_id: int, request: Request, db: Session = Depends(get_db)):
    """Restore an archived denomination row. Money endpoint: editor claim + change reason required."""
    reason = _change_reason(request)
    if not reason:
        raise HTTPException(status_code=400, detail="change reason required")

    row = db.query(CashDenomination).filter(CashDenomination.id == row_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Denomination row not found")

    from backend.app.core.shared import _restore_record
    if not _restore_record(db, request, row, "cash_denominations", "cash_denomination"):
        raise HTTPException(status_code=409, detail="Denomination row is not archived")
    _audit(db, request, "cash_denominations", "restore", record=row, record_type="cash_denomination",
           old_values={"is_archived": True}, new_values={"is_archived": False}, notes=reason)
    db.commit()
    return {"status": "restored", "id": row_id}
