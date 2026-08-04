"""End-to-end API tests for /transactions routes."""

import pytest
from uuid import uuid4

ACCOUNT = "550e8400-e29b-41d4-a716-446655440001"


@pytest.fixture(autouse=True)
def seed_account(engine, truncate_tables):
    """Re-seed the default account after every table truncation.

    The ``truncate_tables`` fixture (autouse, conftest.py) removes the
    seed account inserted by the Alembic migration.  This fixture runs
    *after* truncation and re-inserts the canonical "Main Operating
    Account" so that transaction tests always have a valid account.

    Uses the session-scoped ``engine`` fixture directly to avoid a
    timing dependency on the ``client`` fixture's monkeypatch of
    ``app.db.engine``.
    """
    from sqlalchemy import text

    with engine.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO accounts (id, name, type) VALUES "
                "(:id, :name, :type) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": ACCOUNT, "name": "Main Operating Account", "type": "checking"},
        )
        conn.commit()
    yield


def _headers(key: str) -> dict[str, str]:
    return {"Idempotency-Key": key, "Content-Type": "application/json"}


def _create(client, key: str, **overrides):
    data = {
        "source": "manual",
        "external_id": f"ext-{uuid4().hex[:8]}",
        "account_id": ACCOUNT,
        "amount": -450000,
        "currency": "USD",
        "category": "payroll",
        "description": "test transaction",
        "posted_at": "2026-07-01T00:00:00Z",
    }
    data.update(overrides)
    return client.post("/transactions", headers=_headers(key), json=data)


# ---------------------------------------------------------------------
# POST /transactions
# ---------------------------------------------------------------------
def test_create_transaction_201(client):
    """Happy path: creates a transaction and returns 201."""
    r = _create(client, "k-txn-1")
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "pending"
    assert body["amount"] == -450000
    assert body["category"] == "payroll"
    assert "id" in body
    assert "created_at" in body


def test_duplicate_create_same_body_returns_200(client):
    """Idempotent replay with same body returns existing record with 200."""
    key = "k-txn-dup"
    r1 = _create(client, key)
    assert r1.status_code == 201
    r2 = _create(client, key)
    assert r2.status_code == 200
    assert r2.json()["id"] == r1.json()["id"]


def test_duplicate_create_different_body_returns_409(client):
    """Same idempotency key with different amount returns 409."""
    key = "k-txn-conflict"
    r1 = _create(client, key, amount=-450000)
    assert r1.status_code == 201
    r2 = _create(client, key, amount=-999999)
    assert r2.status_code == 409


def test_create_missing_account_returns_404(client):
    """Non-existent account_id returns 404."""
    r = _create(client, "k-txn-miss", account_id=str(uuid4()))
    assert r.status_code == 404


def test_create_amount_zero_returns_422(client):
    """Amount of 0 returns 422 validation error."""
    r = _create(client, "k-txn-zero", amount=0)
    assert r.status_code == 422


def test_create_missing_required_field_returns_422(client):
    """Missing category returns 422."""
    r = client.post(
        "/transactions",
        headers=_headers("k-no-cat"),
        json={
            "source": "manual",
            "external_id": "ext-001",
            "account_id": ACCOUNT,
            "amount": -1000,
            "posted_at": "2026-07-01T00:00:00Z",
        },
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------
# GET /transactions/{id}
# ---------------------------------------------------------------------
def test_get_transaction_200(client):
    """Retrieve a created transaction by id."""
    r = _create(client, "k-txn-get")
    txn_id = r.json()["id"]
    r2 = client.get(f"/transactions/{txn_id}")
    assert r2.status_code == 200
    assert r2.json()["id"] == txn_id


def test_get_transaction_not_found_404(client):
    """Non-existent transaction id returns 404."""
    r = client.get(f"/transactions/{uuid4()}")
    assert r.status_code == 404


# ---------------------------------------------------------------------
# POST /transactions/sync
# ---------------------------------------------------------------------
def test_sync_returns_200(client):
    """Plaid sync stub returns synced_count and skipped_duplicates."""
    r = client.post(
        "/transactions/sync",
        headers=_headers("k-sync-1"),
        json={"account_id": ACCOUNT},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["synced_count"] == 12
    assert body["skipped_duplicates"] == 3
    assert "last_sync_at" in body


def test_sync_missing_idempotency_key_returns_422(client):
    """Sync without Idempotency-Key header returns 422."""
    r = client.post(
        "/transactions/sync",
        headers={"Content-Type": "application/json"},
        json={"account_id": ACCOUNT},
    )
    assert r.status_code == 422
