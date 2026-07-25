"""Transaction repository: data access for the Transaction aggregate."""
from datetime import datetime
from uuid import UUID
from sqlalchemy.orm import Session
from app.models.transaction import Transaction
from app.models.enums import TransactionSource, TransactionStatus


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
