"""Unit tests for TransactionService immutability guard.

Tests that reconciled transactions reject mutation via _check_mutable,
while PENDING/UNMATCHED transactions remain mutable.
"""
from datetime import datetime
from uuid import UUID, uuid4

import pytest

from app.models.account import Account
from app.models.enums import TransactionSource, TransactionStatus
from app.models.transaction import Transaction
from app.repositories.transaction import TransactionRepository
from app.services.exceptions import InvalidStateTransitionError
from app.services.transaction import TransactionService

# ---------------------------------------------------------------------------
# Test constants
# ---------------------------------------------------------------------------
TEST_ACCOUNT_ID = UUID("550e8400-e29b-41d4-a716-446655440002")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _seed_account(db):
    """Ensure the test account exists (FK required by Transaction)."""
    existing = db.get(Account, TEST_ACCOUNT_ID)
    if existing is not None:
        return existing
    account = Account(id=TEST_ACCOUNT_ID, name="Tx Service Test Acct", type="checking")
    db.add(account)
    db.flush()
    return account


def _create_transaction(db, status=TransactionStatus.PENDING):
    """Create a Transaction using TransactionRepository."""
    repo = TransactionRepository(db)
    return repo.create(
        id=uuid4(),
        account_id=TEST_ACCOUNT_ID,
        idempotency_key=f"ik-txn-svc-{uuid4().hex[:12]}",
        source=TransactionSource.MANUAL,
        external_id=f"ext-{uuid4().hex[:8]}",
        amount=5000,
        currency="USD",
        category="software",
        description="test txn for immutability",
        posted_at=datetime(2026, 7, 15, 12, 0, 0),
    )


# ---------------------------------------------------------------------------
# Test: _check_mutable raises on RECONCILED transactions
# ---------------------------------------------------------------------------
class TestCheckMutableReconciled:
    def test_raises_InvalidStateTransitionError_for_reconciled(self, db):
        """_check_mutable raises when transaction status is RECONCILED."""
        _seed_account(db)
        txn = _create_transaction(db)
        # Set status to RECONCILED (simulating post-reconciliation state)
        txn.status = TransactionStatus.RECONCILED
        db.flush()

        service = TransactionService(db)
        with pytest.raises(InvalidStateTransitionError) as exc_info:
            service._check_mutable(txn)

        # Verify error details
        exc = exc_info.value
        assert exc.current == "reconciled"
        assert exc.attempted == "mutate"

    def test_does_not_raise_for_pending(self, db):
        """_check_mutable does NOT raise when transaction status is PENDING."""
        _seed_account(db)
        txn = _create_transaction(db, status=TransactionStatus.PENDING)

        service = TransactionService(db)
        # Should not raise
        service._check_mutable(txn)

    def test_does_not_raise_for_unmatched(self, db):
        """_check_mutable does NOT raise when transaction status is UNMATCHED."""
        _seed_account(db)
        txn = _create_transaction(db)
        txn.status = TransactionStatus.UNMATCHED
        db.flush()

        service = TransactionService(db)
        # Should not raise
        service._check_mutable(txn)
