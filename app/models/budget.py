"""Budget and BudgetLine ORM models.

Budget is the aggregate root; BudgetLine rows are owned children
(cascade all, delete-orphan). Lines become immutable once the
parent Budget transitions to finalized status (enforced at the
service layer).
"""

from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy import Uuid as SA_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.enums import BudgetStatus


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Budget(Base):
    __tablename__ = "budgets"

    id: Mapped[UUID] = mapped_column(SA_UUID(as_uuid=True), primary_key=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True
    )
    status: Mapped[BudgetStatus] = mapped_column(
        SAEnum(
            BudgetStatus,
            name="budget_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=BudgetStatus.ACTIVE,
    )
    created_at: Mapped[datetime] = mapped_column(default=_utcnow, nullable=False)

    budget_lines: Mapped[list["BudgetLine"]] = relationship(
        back_populates="budget",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="BudgetLine.created_at",
    )
    variance_alerts: Mapped[list["VarianceAlert"]] = relationship(  # noqa: F821
        back_populates="budget",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class BudgetLine(Base):
    __tablename__ = "budget_lines"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="ck_budget_lines_amount_positive"),
        UniqueConstraint(
            "budget_id",
            "category",
            name="uq_budget_lines_budget_category",
        ),
    )

    id: Mapped[UUID] = mapped_column(SA_UUID(as_uuid=True), primary_key=True)
    budget_id: Mapped[UUID] = mapped_column(
        SA_UUID(as_uuid=True),
        ForeignKey("budgets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow, nullable=False)

    budget: Mapped["Budget"] = relationship(back_populates="budget_lines")
