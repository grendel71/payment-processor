"""Reconciliation service: match transactions to payments, list unmatched.

Service does NOT commit. The caller (API route) owns the transaction boundary.

Idempotency strategy:
    Reconciliation is idempotent by nature: once a transaction is reconciled
    to a payment, it stays that way. If a transaction is already matched to
    the same payment, it is a replay → 200 with current state. If matched to
    a DIFFERENT payment, it is a conflict → 409 (the transaction is locked).
    There is no dedicated idempotency-key-per-call dedup table — this is a
    deliberate simplification documented here.
"""

import os
from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.metrics import transactions_reconciled_total
from app.models.enums import TransactionStatus
from app.models.transaction import Transaction
from app.repositories.audit_event import AuditEventRepository
from app.repositories.payment import PaymentRepository
from app.repositories.transaction import TransactionRepository
from app.services.exceptions import (
    IdempotencyConflictError,
    PaymentNotFoundError,
    ReconcileToleranceError,
    TransactionNotFoundError,
)
from app.services.transaction import TransactionService

RECONCILE_TOLERANCE_CENTS: int = int(os.getenv("RECONCILE_TOLERANCE_CENTS", "0"))


class ReconcileService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._transactions = TransactionRepository(session)
        self._payments = PaymentRepository(session)
        self._audit = AuditEventRepository(session)

    def match_transaction(
        self,
        transaction_id: UUID,
        payment_id: UUID,
    ) -> Transaction:
        """Match a transaction to a payment.

        Returns the updated transaction. Raises:
            TransactionNotFoundError if transaction not found.
            PaymentNotFoundError if payment not found.
            InvalidStateTransitionError if already reconciled.
            ReconcileToleranceError if amount difference exceeds tolerance.
        """
        # 1. Load transaction
        txn = self._transactions.get_by_id(transaction_id)
        if txn is None:
            raise TransactionNotFoundError(transaction_id)

        # 2. Load payment
        payment = self._payments.get_by_id(payment_id)
        if payment is None:
            raise PaymentNotFoundError(payment_id)

        # 3. Idempotency: if already reconciled to this payment → replay
        if txn.status == TransactionStatus.RECONCILED:
            if txn.payment_id == payment_id:
                # Replay: same transaction already matched to same payment
                return txn
            # Different payment → conflict (transaction is locked)
            raise IdempotencyConflictError(
                f"transaction {transaction_id} already reconciled to payment {txn.payment_id}"
            )

        # 4. Check mutability (should not happen, but defense in depth)
        TransactionService._check_mutable(txn)

        # 5. Amount tolerance check
        txn_magnitude = abs(txn.amount)
        payment_magnitude = payment.amount
        diff = abs(txn_magnitude - payment_magnitude)
        if diff > RECONCILE_TOLERANCE_CENTS:
            raise ReconcileToleranceError(
                txn.amount, payment.amount, RECONCILE_TOLERANCE_CENTS
            )

        # 6. Perform reconciliation
        txn.status = TransactionStatus.RECONCILED
        txn.payment_id = payment.id
        txn.matched_at = datetime.now(timezone.utc).replace(tzinfo=None)

        # 7. Audit event
        self._audit.create_generic(
            entity_type="transaction",
            entity_id=txn.id,
            event_type="transaction_reconciled",
            payload={
                "payment_id": str(payment.id),
                "amount": txn.amount,
                "matched_at": txn.matched_at.isoformat(),
            },
        )

        # Business metric: increment after successful match (same code path as AuditEvent)
        transactions_reconciled_total.inc()

        return txn

    def get_unmatched(
        self,
        period_start: date,
        period_end: date,
    ) -> list[Transaction]:
        """Return pending transactions whose posted_at falls within the given month.

        period_start and period_end should be month-boundary dates (e.g. 2026-07-01
        to 2026-07-31). This method uses the repository's get_by_period which is
        inclusive on both ends, and filters status=PENDING.
        """
        all_txns = self._transactions.get_by_period(period_start, period_end)
        return [t for t in all_txns if t.status == TransactionStatus.PENDING]
