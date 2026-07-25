"""VarianceAlert ORM model.

Written by the variance analysis engine when the difference between
expected (budget) and actual spending exceeds configured thresholds.
"""
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Enum as SAEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy import Uuid as SA_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.enums import VarianceSeverity


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class VarianceAlert(Base):
    __tablename__ = "variance_alerts"

    id: Mapped[UUID] = mapped_column(SA_UUID(as_uuid=True), primary_key=True)
    # RESTRICT: variance alerts are audit-trail evidence and must not be
    # silently destroyed with their budget.
    budget_id: Mapped[UUID] = mapped_column(
        SA_UUID(as_uuid=True),
        ForeignKey("budgets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[VarianceSeverity] = mapped_column(
        SAEnum(
            VarianceSeverity,
            name="variance_severity",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    actual_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    budget_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    pct_variance: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(default=_utcnow, nullable=False)

    budget: Mapped["Budget"] = relationship(back_populates="variance_alerts")  # noqa: F821
