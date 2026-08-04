"""Transaction repository: data access for the Transaction aggregate."""

from datetime import date, datetime, time
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.enums import TransactionSource, TransactionStatus
from app.models.transaction import Transaction


class TransactionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        id: UUID,
        account_id: UUID,
        idempotency_key: str,
        source: TransactionSource,
        external_id: str,
        amount: int,
        currency: str,
        category: str,
        description: str | None,
        posted_at: datetime,
    ) -> Transaction:
        transaction = Transaction(
            id=id,
            account_id=account_id,
            idempotency_key=idempotency_key,
            source=source,
            external_id=external_id,
            amount=amount,
            currency=currency,
            category=category,
            description=description,
            status=TransactionStatus.PENDING,
            posted_at=posted_at,
        )
        self._session.add(transaction)
        self._session.flush()
        return transaction

    def get_by_id(self, transaction_id: UUID) -> Transaction | None:
        return self._session.get(Transaction, transaction_id)

    def get_by_idempotency(
        self,
        account_id: UUID,
        idempotency_key: str,
    ) -> Transaction | None:
        return (
            self._session.query(Transaction)
            .filter_by(account_id=account_id, idempotency_key=idempotency_key)
            .one_or_none()
        )

    def get_by_external_id(
        self,
        account_id: UUID,
        external_id: str,
    ) -> Transaction | None:
        return (
            self._session.query(Transaction)
            .filter_by(account_id=account_id, external_id=external_id)
            .one_or_none()
        )

    def get_by_period(
        self,
        period_start: date,
        period_end: date,
    ) -> list[Transaction]:
        """Return transactions with posted_at in [period_start, period_end] inclusive.

        Budget dates are ``date``; ``Transaction.posted_at`` is ``datetime``.
        We convert period_start to midnight and period_end to 23:59:59.999999
        so the range is fully inclusive.
        """
        start_dt = datetime.combine(period_start, time.min)
        end_dt = datetime.combine(period_end, time.max)
        return (
            self._session.query(Transaction)
            .filter(
                Transaction.posted_at >= start_dt,
                Transaction.posted_at <= end_dt,
            )
            .all()
        )
