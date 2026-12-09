from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, Numeric, String

from backend.app.core.database import Base, _ist_wall


class CashDenomination(Base):
    __tablename__ = "cash_denominations"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(DateTime(timezone=True), nullable=False, index=True)  # date (IST)
    denomination = Column(Integer, nullable=False)  # note value: 500/200/100/50/20/10/5
    count = Column(Integer, nullable=False)  # number of notes
    amount = Column(Numeric(15, 2), nullable=False)  # count × denomination (money scale 2)
    collection_id = Column(
        Integer, ForeignKey("cash_collections.id", ondelete="SET NULL"), nullable=True, index=True
    )  # which collection this denomination belongs to (optional)
    notes = Column(String(200), nullable=True)
    payer_name = Column(String(100), nullable=True)  # payer / receiver name for this denomination entry
    online_amount = Column(Numeric(15, 2), default=0, nullable=False)  # online payment amount for this date
    sequence = Column(Integer, nullable=False, default=1)  # entry number for the same date
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    updated_at = Column(DateTime(timezone=True), default=_ist_wall, onupdate=_ist_wall)
    is_archived = Column(Boolean, default=False, nullable=False)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    archived_by = Column(Integer, nullable=True)
