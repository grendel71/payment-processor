"""Forecast ORM model.

A point-in-time financial projection. Immutable once written — no
`updated_at` column and no update path in the service layer.

Idempotency key is stored to support replay detection (same pattern as
Budget and Transaction).
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import Integer, String
from sqlalchemy import Uuid as SA_UUID
from sqlalchemy.dialects.postgresql import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Forecast(Base):
    __tablename__ = "forecasts"

    id: Mapped[UUID] = mapped_column(SA_UUID(as_uuid=True), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False
    )
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    projected_balance_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    assumptions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow, nullable=False)
