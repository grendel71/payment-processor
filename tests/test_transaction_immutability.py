"""Tests for DB-level reconciled-transaction immutability trigger."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker


ACCOUNT_ID = "00000000-0000-0000-0000-000000000001"
TXN_ID = "00000000-0000-0000-0000-000000000002"
PAYMENT_ID = "00000000-0000-0000-0000-000000000003"


def _ensure_account(session):
    session.execute(
        text(
            "INSERT INTO accounts (id, name, type) "
            "VALUES (:id, 'test', 'checking') "
            "ON CONFLICT DO NOTHING"
        ),
        {"id": ACCOUNT_ID},
    )
    session.flush()


def _ensure_payment(session):
    session.execute(
        text(
            "INSERT INTO payments (id, merchant_id, idempotency_key, amount, status, "
            "version, created_at, updated_at) "
            "VALUES (:id, :merchant, 'ik-payment', 1000, 'settled', 1, now(), now()) "
            "ON CONFLICT DO NOTHING"
        ),
        {"id": PAYMENT_ID, "merchant": "00000000-0000-0000-0000-000000000001"},
    )
    session.flush()


def _insert_reconciled_txn(session):
    _ensure_account(session)
    _ensure_payment(session)
    session.execute(
        text(
            "INSERT INTO transactions (id, account_id, idempotency_key, source, "
            "external_id, amount, currency, category, description, status, posted_at, "
            "created_at, payment_id, matched_at) "
            "VALUES (:id, :aid, 'ik-txn', 'manual', 'ext-txn', -1000, 'USD', "
            "'food', NULL, 'reconciled', now(), now(), :pid, now())"
        ),
        {"id": TXN_ID, "aid": ACCOUNT_ID, "pid": PAYMENT_ID},
    )
    session.flush()


@pytest.fixture
def session_with_txn(engine):
    """Create a session bound to the test DB engine, insert reconciled txn."""
    SessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        future=True,
        expire_on_commit=False,
    )
    s = SessionLocal()
    _insert_reconciled_txn(s)
    try:
        yield s
    finally:
        s.rollback()
        s.close()


def test_update_reconciled_transaction_raises(session_with_txn):
    """Updating a reconciled transaction must fail with a DB-level error."""
    with pytest.raises(DBAPIError) as exc_info:
        session_with_txn.execute(
            text("UPDATE transactions SET amount = -999 WHERE id = :id"),
            {"id": TXN_ID},
        )
    assert "immutable" in str(exc_info.value).lower()


def test_delete_reconciled_transaction_raises(session_with_txn):
    """Deleting a reconciled transaction must fail with a DB-level error."""
    with pytest.raises(DBAPIError) as exc_info:
        session_with_txn.execute(
            text("DELETE FROM transactions WHERE id = :id"),
            {"id": TXN_ID},
        )
    assert "immutable" in str(exc_info.value).lower()


def test_update_pending_transaction_succeeds(session_with_txn):
    """A non-reconciled (pending) transaction can still be updated."""
    session_with_txn.execute(
        text(
            "INSERT INTO transactions (id, account_id, idempotency_key, source, "
            "external_id, amount, currency, category, description, status, posted_at, "
            "created_at) "
            "VALUES (:id, :aid, 'ik-pending', 'manual', 'ext-pending', -500, 'USD', "
            "'supplies', NULL, 'pending', now(), now())"
        ),
        {"id": "00000000-0000-0000-0000-000000000010", "aid": ACCOUNT_ID},
    )
    session_with_txn.execute(
        text(
            "UPDATE transactions SET amount = -600 "
            "WHERE id = :id"
        ),
        {"id": "00000000-0000-0000-0000-000000000010"},
    )
    result = session_with_txn.execute(
        text("SELECT amount FROM transactions WHERE id = :id"),
        {"id": "00000000-0000-0000-0000-000000000010"},
    ).scalar()
    assert result == -600
