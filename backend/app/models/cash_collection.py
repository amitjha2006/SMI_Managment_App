from sqlalchemy import Boolean, Column, DateTime, Integer, Numeric, String, Text

from backend.app.core.database import Base, _ist_wall


class CashCollection(Base):
    __tablename__ = "cash_collections"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(DateTime(timezone=True), nullable=False, index=True)  # collection date (IST)
    amount = Column(Numeric(15, 2), nullable=False)  # total amount collected
    mode = Column(String(20), nullable=False)  # Cash / Online / Mixed
    collector_name = Column(String(100), nullable=False)
    payer_name = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    updated_at = Column(DateTime(timezone=True), default=_ist_wall, onupdate=_ist_wall)
    is_archived = Column(Boolean, default=False, nullable=False)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    archived_by = Column(Integer, nullable=True)
