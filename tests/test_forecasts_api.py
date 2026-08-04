"""End-to-end API tests for /forecasts routes.

Follows the same fixture/header style as tests/test_budgets_api.py.
Forecast generation requires >= 30 distinct posted_at days; tests that
exercise the 201 happy path seed that history. Tests that verify
validation (422) do not need any seeded data.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest


# --- Helpers ---


def _headers(key: str) -> dict[str, str]:
    return {"Idempotency-Key": key, "Content-Type": "application/json"}


def _create_payload(**overrides):
    data = {"horizon_days": 90}
    data.update(overrides)
    return data


def _create(client, key: str, **overrides):
    return client.post(
        "/forecasts",
        headers=_headers(key),
        json=_create_payload(**overrides),
    )


ACCOUNT_ID = "550e8400-e29b-41d4-a716-446655440001"


@pytest.fixture()
def seed_account(engine, truncate_tables):
    """Seed the default account after table truncation so transaction
    inserts don't fail on the FK constraint."""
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
    yield


def _seed_transactions(engine, records: list[dict]):
    """Insert raw transaction rows via the test engine.

    ``records`` is a list of dicts; callers typically specify category,
    amount, and posted_at. All other columns get sensible defaults.
    """
    from sqlalchemy import text

    with engine.connect() as conn:
        for rec in records:
            rec.setdefault("id", str(uuid4()))
            rec.setdefault("account_id", ACCOUNT_ID)
            rec.setdefault("idempotency_key", f"seed-{uuid4().hex[:8]}")
            rec.setdefault("source", "manual")
            rec.setdefault("external_id", f"ext-{uuid4().hex[:8]}")
            rec.setdefault("amount", 0)
            rec.setdefault("currency", "USD")
            rec.setdefault("category", "uncategorised")
            rec.setdefault("description", "forecast test seed")
            rec.setdefault("status", "pending")
            rec.setdefault("posted_at", "2026-07-15 00:00:00")
            rec.setdefault(
                "created_at",
                datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
            )
            conn.execute(
                text(
                    "INSERT INTO transactions "
                    "(id, account_id, idempotency_key, source, external_id, "
                    " amount, currency, category, description, status, "
                    " posted_at, created_at) "
                    "VALUES "
                    "(:id, :account_id, :idempotency_key, :source, :external_id, "
                    " :amount, :currency, :category, :description, :status, "
                    " :posted_at, :created_at)"
                ),
                rec,
            )
        conn.commit()


def _seed_30_days_transactions(engine, seed_account):
    """Seed 30 distinct days of transactions (minimum needed for forecast)."""
    records = []
    base = datetime(2026, 7, 1, 12, 0, 0)
    for i in range(30):
        posted = base + timedelta(days=i)
        records.append(
            {
                "category": "general",
                "amount": -900,  # -$9.00 per day (mirrors forecast service test fixture)
                "posted_at": posted.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
    _seed_transactions(engine, records)


# ============================================================================
# TEST #12: POST /forecasts — 201 projection (happy path)
# ============================================================================
def test_create_forecast_201(client, engine, seed_account):
    """Create a forecast with valid horizon_days=90, returns 201 with
    correct response shape per Sprint 2 doc."""
    _seed_30_days_transactions(engine, seed_account)

    r = _create(client, "k-fc-201")
    assert r.status_code == 201, f"expected 201, got {r.status_code}: {r.text}"
    body = r.json()

    assert "id" in body
    assert body["horizon_days"] == 90
    assert isinstance(body["projected_balance_cents"], int)
    assert isinstance(body["assumptions"], list)
    assert len(body["assumptions"]) > 0
    assert "created_at" in body
    # Forecast is deterministic: 30 days of -900 = -27000 current balance,
    # daily_net_avg = int(-27000/90) = -300,
    # projected = -27000 + (-300 * 90) = -27000 - 27000 = -54000
    assert body["projected_balance_cents"] == -54_000, (
        f"expected -54000, got {body['projected_balance_cents']}"
    )


# ============================================================================
# TEST #13: POST /forecasts — 400 insufficient history
# ============================================================================
def test_create_forecast_insufficient_history_400(client, engine, seed_account):
    """Less than 30 distinct days of transaction history returns 400 Bad Request."""
    records = []
    base = datetime(2026, 7, 1, 12, 0, 0)
    for i in range(5):  # only 5 days
        posted = base + timedelta(days=i)
        records.append(
            {
                "category": "general",
                "amount": -900,
                "posted_at": posted.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
    _seed_transactions(engine, records)

    r = _create(client, "k-fc-insuff")
    assert r.status_code == 400, f"expected 400, got {r.status_code}: {r.text}"
    body = r.json()
    assert "detail" in body
    assert "30" in body["detail"] or "distinct" in body["detail"]


# ============================================================================
# POST /forecasts — 422 bad horizon
# ============================================================================
def test_create_forecast_horizon_zero_returns_422(client):
    """horizon_days=0 fails Pydantic validation (ge=1), returns 422."""
    r = _create(client, "k-fc-zero", horizon_days=0)
    assert r.status_code == 422


def test_create_forecast_horizon_366_returns_422(client):
    """horizon_days=366 fails Pydantic validation (le=365), returns 422."""
    r = _create(client, "k-fc-366", horizon_days=366)
    assert r.status_code == 422


# ============================================================================
# POST /forecasts — missing idempotency key header
# ============================================================================
def test_create_forecast_missing_idempotency_key_returns_422(client):
    """POST without Idempotency-Key header returns 422."""
    r = client.post(
        "/forecasts",
        headers={"Content-Type": "application/json"},
        json=_create_payload(),
    )
    assert r.status_code == 422


# ============================================================================
# POST /forecasts — idempotent replay 200
# ============================================================================
def test_create_forecast_idempotent_replay_200(client, engine, seed_account):
    """Same idempotency key with same horizon_days returns 200 + existing forecast."""
    _seed_30_days_transactions(engine, seed_account)

    key = "k-fc-idem-1"
    r1 = _create(client, key)
    assert r1.status_code == 201
    body1 = r1.json()

    r2 = _create(client, key)
    assert r2.status_code == 200, f"expected 200 replay, got {r2.status_code}"
    body2 = r2.json()
    assert body2["id"] == body1["id"]
    assert body2["horizon_days"] == body1["horizon_days"]
    assert body2["projected_balance_cents"] == body1["projected_balance_cents"]


def test_create_forecast_idempotent_conflict_409(client, engine, seed_account):
    """Same idempotency key with different horizon_days returns 409 Conflict."""
    _seed_30_days_transactions(engine, seed_account)

    key = "k-fc-idem-diff"
    r1 = _create(client, key, horizon_days=90)
    assert r1.status_code == 201

    r2 = _create(client, key, horizon_days=30)
    assert r2.status_code == 409, f"expected 409, got {r2.status_code}"
    assert "detail" in r2.json()


# ============================================================================
# GET /forecasts/{id} — 200 + 404
# ============================================================================
def test_get_forecast_200(client, engine, seed_account):
    """Retrieve a created forecast by id returns 200."""
    _seed_30_days_transactions(engine, seed_account)

    r1 = _create(client, "k-fc-get-1")
    assert r1.status_code == 201
    forecast_id = r1.json()["id"]

    r2 = client.get(f"/forecasts/{forecast_id}")
    assert r2.status_code == 200
    assert r2.json()["id"] == forecast_id
    assert r2.json()["horizon_days"] == 90


def test_get_forecast_not_found_404(client):
    """Non-existent forecast id returns 404."""
    r = client.get(f"/forecasts/{uuid4()}")
    assert r.status_code == 404


# ============================================================================
# Audit event verification
# ============================================================================
def test_forecast_creation_writes_audit_event(client, engine, seed_account):
    """Creating a forecast writes an audit event with event_type='forecast_created'
    and entity_type='forecast'."""
    from sqlalchemy import text

    _seed_30_days_transactions(engine, seed_account)

    r = _create(client, "k-fc-audit")
    assert r.status_code == 201
    forecast_id = r.json()["id"]

    from app import db as db_module

    with db_module.SessionLocal() as db:
        row = db.execute(
            text(
                "SELECT event_type, entity_type, entity_id::text, payload "
                "FROM audit_events "
                "WHERE entity_id = :eid "
                "ORDER BY created_at DESC LIMIT 1"
            ),
            {"eid": forecast_id},
        ).fetchone()

    assert row is not None, "expected audit event for forecast creation"
    assert row.event_type == "forecast_created", (
        f"expected 'forecast_created', got {row.event_type!r}"
    )
    assert row.entity_type == "forecast"
    assert row.payload.get("horizon_days") == 90
    assert "projected_balance_cents" in row.payload
