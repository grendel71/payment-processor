"""End-to-end API tests for /reconcile routes.

Tests follow the pattern from test_budgets_api.py and test_variance_api.py:
- Fixture helpers for request building
- Tests against real Postgres via FastAPI TestClient
- Seed data pushed directly via the test engine
"""

import pytest
from datetime import datetime, timezone
from uuid import uuid4

ACCOUNT_ID = "550e8400-e29b-41d4-a716-446655440001"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _headers(key: str) -> dict[str, str]:
    return {"Idempotency-Key": key, "Content-Type": "application/json"}


def _seed_account(engine):
    """Ensure the default account exists."""
    from sqlalchemy import text

    with engine.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO accounts (id, name, type) VALUES "
                "(:id, :name, :type) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": ACCOUNT_ID, "name": "Main Operating Account", "type": "checking"},
        )
        conn.commit()


def _seed_payment(
    engine,
    payment_id: str,
    amount: int,
    merchant_id: str = "00000000-0000-0000-0000-000000000001",
):
    """Insert a payment row directly into the test DB."""
    from sqlalchemy import text

    with engine.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO payments (id, merchant_id, idempotency_key, amount, status, version, created_at, updated_at) "
                "VALUES (:id, :merchant_id, :idempotency_key, :amount, 'pending', 1, now(), now())"
            ),
            {
                "id": payment_id,
                "merchant_id": merchant_id,
                "idempotency_key": f"seed-pmt-{payment_id[:8]}",
                "amount": amount,
            },
        )
        conn.commit()


def _seed_transaction(
    engine,
    txn_id: str,
    amount: int,
    status: str = "pending",
    posted_at: str = "2026-07-15 00:00:00",
    payment_id: str | None = None,
    matched_at: str | None = None,
):
    """Insert a transaction row directly into the test DB."""
    from sqlalchemy import text

    with engine.connect() as conn:
        cols = [
            "id",
            "account_id",
            "idempotency_key",
            "source",
            "external_id",
            "amount",
            "currency",
            "category",
            "description",
            "status",
            "posted_at",
            "created_at",
        ]
        vals = {
            "id": txn_id,
            "account_id": ACCOUNT_ID,
            "idempotency_key": f"seed-txn-{txn_id[:8]}",
            "source": "manual",
            "external_id": f"ext-{txn_id[:8]}",
            "amount": amount,
            "currency": "USD",
            "category": "payroll",
            "description": "test transaction",
            "status": status,
            "posted_at": posted_at,
            "created_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        }
        if payment_id is not None:
            cols.append("payment_id")
            vals["payment_id"] = payment_id
        if matched_at is not None:
            cols.append("matched_at")
            vals["matched_at"] = matched_at
        col_names = ", ".join(cols)
        placeholders = ", ".join(f":{c}" for c in cols)
        conn.execute(
            text(f"INSERT INTO transactions ({col_names}) VALUES ({placeholders})"),
            vals,
        )
        conn.commit()


# ---------------------------------------------------------------------------
# AUTOUSEd fixture: re-seed account after every table truncation
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def seed_account_fixture(engine, truncate_tables):
    """Re-seed the default account after every table truncation."""
    _seed_account(engine)
    yield


# ============================================================================
# POST /reconcile/match
# ============================================================================


# ---------------------------------------------------------------------------
# Required test #7: Happy path — match a transaction to a payment
# ---------------------------------------------------------------------------
def test_match_happy_path(client, engine):
    """POST /reconcile/match succeeds: transaction marked reconciled, audit written."""
    txn_id = str(uuid4())
    pmt_id = str(uuid4())

    _seed_transaction(engine, txn_id, amount=-450000, status="pending")
    _seed_payment(engine, pmt_id, amount=450000)

    r = client.post(
        "/reconcile/match",
        headers=_headers("k-match-happy"),
        json={"transaction_id": txn_id, "payment_id": pmt_id},
    )
    assert r.status_code == 200, f"unexpected {r.status_code}: {r.text}"
    body = r.json()
    assert body["transaction_id"] == txn_id
    assert body["payment_id"] == pmt_id
    assert body["status"] == "reconciled"
    assert body["matched_at"] is not None

    # Verify DB state
    from sqlalchemy import text

    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT status, payment_id, matched_at FROM transactions WHERE id = :id"
            ),
            {"id": txn_id},
        ).fetchone()
        assert row is not None
        assert row[0] == "reconciled"
        assert str(row[1]) == pmt_id
        assert row[2] is not None


# ---------------------------------------------------------------------------
# Required test #8: Already reconciled → 409
# ---------------------------------------------------------------------------
def test_match_already_reconciled_returns_409(client, engine):
    """Matching an already-reconciled transaction to a different payment returns 409."""
    txn_id = str(uuid4())
    pmt_id_1 = str(uuid4())
    pmt_id_2 = str(uuid4())

    now = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
    # Seed payments FIRST (FK constraint requires payment to exist before transaction references it)
    _seed_payment(engine, pmt_id_1, amount=450000)
    _seed_payment(engine, pmt_id_2, amount=450000)
    _seed_transaction(
        engine,
        txn_id,
        amount=-450000,
        status="reconciled",
        payment_id=pmt_id_1,
        matched_at=now,
    )

    r = client.post(
        "/reconcile/match",
        headers=_headers("k-match-409"),
        json={"transaction_id": txn_id, "payment_id": pmt_id_2},
    )
    assert r.status_code == 409, f"unexpected {r.status_code}: {r.text}"
    assert "detail" in r.json()


# ---------------------------------------------------------------------------
# Idempotent replay: same txn+payment already reconciled → 200
# ---------------------------------------------------------------------------
def test_match_idempotent_replay_returns_200(client, engine):
    """Replaying the same match (same txn_id + payment_id) returns 200 OK."""
    txn_id = str(uuid4())
    pmt_id = str(uuid4())

    now = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
    # Seed payment FIRST (FK constraint)
    _seed_payment(engine, pmt_id, amount=450000)
    _seed_transaction(
        engine,
        txn_id,
        amount=-450000,
        status="reconciled",
        payment_id=pmt_id,
        matched_at=now,
    )

    r = client.post(
        "/reconcile/match",
        headers=_headers("k-match-replay"),
        json={"transaction_id": txn_id, "payment_id": pmt_id},
    )
    assert r.status_code == 200, f"unexpected {r.status_code}: {r.text}"
    body = r.json()
    assert body["status"] == "reconciled"
    assert body["payment_id"] == pmt_id


# ---------------------------------------------------------------------------
# 422 tolerance exceeded
# ---------------------------------------------------------------------------
def test_match_tolerance_exceeded_returns_422(client, engine):
    """When |txn.amount| - payment.amount > RECONCILE_TOLERANCE_CENTS, returns 422."""
    txn_id = str(uuid4())
    pmt_id = str(uuid4())

    _seed_transaction(engine, txn_id, amount=-450000, status="pending")
    _seed_payment(engine, pmt_id, amount=460000)  # 10,000 cents difference

    r = client.post(
        "/reconcile/match",
        headers=_headers("k-match-tolerance"),
        json={"transaction_id": txn_id, "payment_id": pmt_id},
    )
    assert r.status_code == 422, f"unexpected {r.status_code}: {r.text}"
    assert "tolerance exceeded" in r.json()["detail"]


# ---------------------------------------------------------------------------
# 404 transaction not found
# ---------------------------------------------------------------------------
def test_match_transaction_not_found_returns_404(client, engine):
    """When transaction_id doesn't exist, returns 404."""
    txn_id = str(uuid4())
    pmt_id = str(uuid4())
    _seed_payment(engine, pmt_id, amount=450000)

    r = client.post(
        "/reconcile/match",
        headers=_headers("k-match-404-txn"),
        json={"transaction_id": txn_id, "payment_id": pmt_id},
    )
    assert r.status_code == 404, f"unexpected {r.status_code}: {r.text}"
    assert "detail" in r.json()


# ---------------------------------------------------------------------------
# 404 payment not found
# ---------------------------------------------------------------------------
def test_match_payment_not_found_returns_404(client, engine):
    """When payment_id doesn't exist, returns 404."""
    txn_id = str(uuid4())
    pmt_id = str(uuid4())
    _seed_transaction(engine, txn_id, amount=-450000, status="pending")

    r = client.post(
        "/reconcile/match",
        headers=_headers("k-match-404-pmt"),
        json={"transaction_id": txn_id, "payment_id": pmt_id},
    )
    assert r.status_code == 404, f"unexpected {r.status_code}: {r.text}"
    assert "detail" in r.json()


# ---------------------------------------------------------------------------
# Audit event written
# ---------------------------------------------------------------------------
def test_match_writes_audit_event(client, engine):
    """A successful match writes an AuditEvent with event_type='transaction_reconciled'."""
    txn_id = str(uuid4())
    pmt_id = str(uuid4())

    _seed_transaction(engine, txn_id, amount=-450000, status="pending")
    _seed_payment(engine, pmt_id, amount=450000)

    r = client.post(
        "/reconcile/match",
        headers=_headers("k-match-audit"),
        json={"transaction_id": txn_id, "payment_id": pmt_id},
    )
    assert r.status_code == 200

    from sqlalchemy import text

    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT event_type, entity_type, entity_id, payload "
                "FROM audit_events WHERE entity_id = :eid AND event_type = :etype"
            ),
            {"eid": txn_id, "etype": "transaction_reconciled"},
        ).fetchone()
        assert row is not None, "Expected audit event for transaction_reconciled"
        assert row[0] == "transaction_reconciled"
        assert row[1] == "transaction"
        assert str(row[2]) == txn_id
        assert "payment_id" in row[3]


# ============================================================================
# GET /reconcile/unmatched
# ============================================================================


def test_list_unmatched_returns_pending_in_period(client, engine):
    """GET /reconcile/unmatched?period=2026-07 returns only pending transactions in 2026-07."""
    txn_1 = str(uuid4())
    txn_2 = str(uuid4())
    txn_3 = str(uuid4())

    # Pending in July → should be listed
    _seed_transaction(
        engine, txn_1, amount=-100000, status="pending", posted_at="2026-07-05 00:00:00"
    )
    # Pending in July → should be listed
    _seed_transaction(
        engine, txn_2, amount=-200000, status="pending", posted_at="2026-07-31 23:59:59"
    )
    # Reconciled in July → should NOT be listed
    now = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
    pmt_id = str(uuid4())
    _seed_payment(engine, pmt_id, amount=200000)
    _seed_transaction(
        engine,
        txn_3,
        amount=-200000,
        status="reconciled",
        posted_at="2026-07-15 00:00:00",
        payment_id=pmt_id,
        matched_at=now,
    )

    r = client.get("/reconcile/unmatched?period=2026-07")
    assert r.status_code == 200, f"unexpected {r.status_code}: {r.text}"
    body = r.json()
    assert isinstance(body, list)
    txn_ids = {item["id"] for item in body}
    assert txn_1 in txn_ids
    assert txn_2 in txn_ids
    assert txn_3 not in txn_ids  # reconciled, not pending


def test_list_unmatched_empty_period_returns_empty_array(client, engine):
    """GET /reconcile/unmatched with a month that has no pending transactions returns []."""
    r = client.get("/reconcile/unmatched?period=2026-06")
    assert r.status_code == 200
    assert r.json() == []


def test_list_unmatched_missing_period_returns_422(client):
    """Missing period query parameter returns validation error (422 or 400)."""
    r = client.get("/reconcile/unmatched")
    assert r.status_code in (422, 400)


def test_list_unmatched_invalid_period_format_returns_422(client):
    """Invalid period format (not YYYY-MM) returns 422."""
    r = client.get("/reconcile/unmatched?period=invalid")
    assert r.status_code == 422
