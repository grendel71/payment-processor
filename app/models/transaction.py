"""Transaction ORM model."""

from datetime import datetime, timezone
from uuid import UUID
from sqlalchemy import Enum as SAEnum, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy import Uuid as SA_UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base
from app.models.enums import TransactionSource, TransactionStatus


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "idempotency_key",
            name="uq_account_idempotency",
        ),
    )

    id: Mapped[UUID] = mapped_column(SA_UUID(as_uuid=True), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        SA_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[TransactionSource] = mapped_column(
        SAEnum(
            TransactionSource,
            name="transaction_source",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[TransactionStatus] = mapped_column(
        SAEnum(
            TransactionStatus,
            name="transaction_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=TransactionStatus.PENDING,
    )
    posted_at: Mapped[datetime] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow, nullable=False)
    payment_id: Mapped[UUID | None] = mapped_column(
        SA_UUID(as_uuid=True),
        ForeignKey("payments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    matched_at: Mapped[datetime | None] = mapped_column(nullable=True, default=None)
