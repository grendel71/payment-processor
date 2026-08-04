"""Transaction service: idempotent ingest, Plaid sync, audit.

The service does NOT commit. The caller (API route) owns the transaction
boundary and calls session.commit() once the service call returns.
"""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.metrics import transactions_ingested_total
from app.models.enums import TransactionSource, TransactionStatus
from app.models.transaction import Transaction
from app.repositories.account import AccountRepository
from app.repositories.audit_event import AuditEventRepository
from app.repositories.transaction import TransactionRepository
from app.services.exceptions import (
    AccountNotFoundError,
    IdempotencyConflictError,
    InvalidStateTransitionError,
    TransactionNotFoundError,
)


class TransactionService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._transactions = TransactionRepository(session)
        self._accounts = AccountRepository(session)
        self._audit = AuditEventRepository(session)

    @staticmethod
    def _check_mutable(txn: Transaction) -> None:
        """Raise InvalidStateTransitionError if the transaction is reconciled.

        Reconciled transactions are immutable — no further status changes
        or attribute updates are permitted. This guard must be called at
        the top of every mutation method (e.g. reconciliation match, status
        updates added in later tasks).
        """
        if txn.status == TransactionStatus.RECONCILED:
            raise InvalidStateTransitionError(
                txn.id,
                txn.status.value,
                "mutate",
                entity_type="transaction",
            )

    def create_transaction(
        self,
        *,
        account_id: UUID,
        idempotency_key: str,
        source: str,
        external_id: str,
        amount: int,
        currency: str,
        category: str,
        description: str | None,
        posted_at: datetime,
    ) -> tuple[Transaction, bool]:
        """Create a transaction or replay an existing idempotent request.

        Returns (transaction, newly_created). On a replay with matching fields,
        returns the existing transaction and newly_created=False. On a replay
        with mismatched fields, raises IdempotencyConflictError.
        """
        # Validate account exists
        account = self._accounts.get_by_id(account_id)
        if account is None:
            raise AccountNotFoundError(account_id)

        # Check idempotency using external_id as the key
        existing = self._transactions.get_by_idempotency(account_id, idempotency_key)
        if existing is not None:
            # Compare relevant fields to detect conflicts
            if (
                existing.amount != amount
                or existing.category != category
                or existing.source != source
            ):
                raise IdempotencyConflictError(idempotency_key)
            return existing, False

        # Create new transaction
        transaction = self._transactions.create(
            id=uuid4(),
            account_id=account_id,
            idempotency_key=idempotency_key,
            source=TransactionSource(source),
            external_id=external_id,
            amount=amount,
            currency=currency,
            category=category,
            description=description,
            posted_at=posted_at,
        )

        # Audit event
        self._audit.create_generic(
            entity_type="transaction",
            entity_id=transaction.id,
            event_type="transaction_created",
            payload={
                "source": source,
                "amount": amount,
                "category": category,
                "status": TransactionStatus.PENDING.value,
            },
        )

        # Business metric: increment after successful create (same code path as AuditEvent)
        transactions_ingested_total.labels(source=source).inc()

        return transaction, True

    def get_transaction(self, transaction_id: UUID) -> Transaction:
        """Get transaction by ID, raise TransactionNotFoundError if not found."""
        transaction = self._transactions.get_by_id(transaction_id)
        if transaction is None:
            raise TransactionNotFoundError(transaction_id)
        return transaction

    def sync_transactions(
        self,
        account_id: UUID,
        idempotency_key: str,
    ) -> dict:
        """Stub Plaid sync implementation.

        In production, this would:
        1. Call Plaid API to fetch transactions
        2. Deduplicate by external_id
        3. Insert new transactions
        4. Return sync stats

        For now, returns mock data.
        """
        # Validate account exists
        account = self._accounts.get_by_id(account_id)
        if account is None:
            raise AccountNotFoundError(account_id)

        # Stub implementation: return mock sync stats
        return {
            "synced_count": 12,
            "skipped_duplicates": 3,
            "last_sync_at": datetime.now(timezone.utc).replace(tzinfo=None),
        }
