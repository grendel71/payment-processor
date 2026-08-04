"""CloseRun ORM model.

A close run represents a month-end close process with state machine transitions.
Period uniqueness is enforced via unique constraint on the period column.
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import Enum as SAEnum, Integer, String
from sqlalchemy import Uuid as SA_UUID
from sqlalchemy.dialects.postgresql import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.enums import CloseRunStatus


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class CloseRun(Base):
    __tablename__ = "close_runs"

    id: Mapped[UUID] = mapped_column(SA_UUID(as_uuid=True), primary_key=True)
    period: Mapped[str] = mapped_column(
        String(7), nullable=False, unique=True
    )  # YYYY-MM
    status: Mapped[CloseRunStatus] = mapped_column(
        SAEnum(
            CloseRunStatus,
            name="close_run_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=CloseRunStatus.OPEN,
    )
    unmatched_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    report_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=_utcnow, onupdate=_utcnow, nullable=False
    )
