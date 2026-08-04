"""Parametrized audit-event coverage tests for Sprint 2 required test #14.

Verifies that an AuditEvent row is written for every major state change:
  - Budget creation   (entity_type=budget,       event_type=budget_created)
  - Transaction creation   (entity_type=transaction,   event_type=transaction_created)
  - Transaction reconciliation (entity_type=transaction, event_type=transaction_reconciled)
  - Close run creation   (entity_type=close_run,       event_type=close_run_transitioned)
  - Close run finalize   (entity_type=close_run,       event_type=close_run_finalized)
  - Forecast creation   (entity_type=forecast,       event_type=forecast_created)

Each parametrized case:
  1. Runs an action (API via TestClient) that triggers the state change
  2. Directly queries the audit_events table and asserts the correct
     entity_type + event_type row exists
"""
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

# ----------------------------------------------------------------------------
# Shared constants and autouse fixtures
# ----------------------------------------------------------------------------
ACCOUNT_ID = "550e8400-e29b-41d4-a716-446655440001"


@pytest.fixture(autouse=True)
def seed_account(engine, truncate_tables):
    """Re-seed the default account after every table truncation.

    Many actions (transaction create, reconcile, forecast) depend on the
    canonical account existing.  This fixture is scoped to this file via
    ``autouse=True``.
    """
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


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def _headers(key: str) -> dict[str, str]:
    return {"Idempotency-Key": key, "Content-Type": "application/json"}


def _execute_sql(engine, stmt: str, params: dict | None = None) -> None:
    """Run a raw SQL statement against the test engine (with commit)."""
    with engine.connect() as conn:
        conn.execute(text(stmt), params or {})
        conn.commit()


def _assert_audit_event(engine, entity_id: str, entity_type: str, event_type: str) -> None:
    """Assert that an audit event row exists for the given entity + type."""
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT event_type, entity_type, entity_id::text "
                "FROM audit_events "
                "WHERE entity_id = :eid "
                "  AND entity_type = :etype "
                "  AND event_type = :evtype "
                "ORDER BY created_at DESC LIMIT 1"
            ),
            {"eid": entity_id, "etype": entity_type, "evtype": event_type},
        ).fetchone()

    assert row is not None, (
        f"expected audit event entity_type={entity_type!r}, "
        f"event_type={event_type!r} for entity_id={entity_id!r}"
    )
    assert row.event_type == event_type
    assert row.entity_type == entity_type


# ----------------------------------------------------------------------------
# Action functions (one per state change)
# ----------------------------------------------------------------------------
def _action_create_budget(client, engine):
    """Create a budget via POST /budgets → 201."""
    r = client.post(
        "/budgets",
        headers=_headers("k-audit-budget"),
        json={
            "period_start": "2026-07-01",
            "period_end": "2026-09-30",
            "lines": [{"category": "payroll", "amount_cents": 135000000}],
        },
    )
    assert r.status_code == 201, f"budget create failed: {r.text}"
    return r.json()["id"]


def _action_create_transaction(client, engine):
    """Create a transaction via POST /transactions → 201."""
    r = client.post(
        "/transactions",
        headers=_headers("k-audit-txn"),
        json={
            "source": "manual",
            "external_id": f"ext-{uuid4().hex[:8]}",
            "account_id": ACCOUNT_ID,
            "amount": -450000,
            "currency": "USD",
            "category": "payroll",
            "description": "test transaction for audit",
            "posted_at": "2026-07-01T00:00:00Z",
        },
    )
    assert r.status_code == 201, f"transaction create failed: {r.text}"
    return r.json()["id"]


def _action_reconcile(client, engine):
    """Seed a transaction + payment, then reconcile via POST /reconcile/match."""
    txn_id = str(uuid4())
    pmt_id = str(uuid4())

    # Seed transaction
    _execute_sql(
        engine,
        "INSERT INTO transactions (id, account_id, idempotency_key, source, external_id, "
        "    amount, currency, category, description, status, posted_at, created_at) "
        "VALUES (:id, :account_id, :ik, 'manual', :ext_id, :amount, 'USD', 'payroll', "
        "    'test', 'pending', '2026-07-15 00:00:00', now())",
        {
            "id": txn_id,
            "account_id": ACCOUNT_ID,
            "ik": f"seed-{uuid4().hex[:8]}",
            "ext_id": f"ext-{uuid4().hex[:8]}",
            "amount": -450000,
        },
    )

    # Seed payment
    _execute_sql(
        engine,
        "INSERT INTO payments (id, merchant_id, idempotency_key, amount, status, version, created_at, updated_at) "
        "VALUES (:id, :merchant_id, :ik, :amount, 'pending', 1, now(), now())",
        {
            "id": pmt_id,
            "merchant_id": str(uuid4()),
            "ik": f"seed-{uuid4().hex[:8]}",
            "amount": 450000,
        },
    )

    # Reconcile
    r = client.post(
        "/reconcile/match",
        headers=_headers("k-audit-reconcile"),
        json={"transaction_id": txn_id, "payment_id": pmt_id},
    )
    assert r.status_code == 200, f"reconcile failed: {r.text}"
    return txn_id


def _action_create_close_run(client, engine):
    """Create a close run (auto-advances OPEN→RECONCILING→REVIEWING).

    The auto-transitions each emit a close_run_transitioned audit event.
    """
    r = client.post(
        "/close/runs",
        headers=_headers("k-audit-close-run"),
        json={"period": "2027-07"},
    )
    assert r.status_code == 201, f"close run create failed: {r.text}"
    return r.json()["id"]


def _action_finalize_close_run(client, engine):
    """Finalize a close run via POST /close/runs/{id}/finalize.

    Creates a close run first (which auto-advances to REVIEWING), then finalizes.
    The finalize route writes a close_run_finalized audit event.
    """
    # Create (auto-advances OPEN → RECONCILING → REVIEWING)
    r_create = client.post(
        "/close/runs",
        headers=_headers("k-audit-cr-create"),
        json={"period": "2027-08"},
    )
    assert r_create.status_code == 201, f"close run pre-create failed: {r_create.text}"
    close_run_id = r_create.json()["id"]

    # Finalize (REVIEWING → FINALIZED)
    r_finalize = client.post(
        f"/close/runs/{close_run_id}/finalize",
        headers=_headers("k-audit-cr-finalize"),
    )
    assert r_finalize.status_code == 200, f"close run finalize failed: {r_finalize.text}"
    return close_run_id


def _action_create_forecast(client, engine):
    """Create a forecast via POST /forecasts after seeding 30 days of history."""
    # Seed 30 distinct days of transactions (minimum for forecast)
    base = datetime(2026, 7, 1, 12, 0, 0)
    for day_offset in range(30):
        posted = base + timedelta(days=day_offset)
        _execute_sql(
            engine,
            "INSERT INTO transactions (id, account_id, idempotency_key, source, external_id, "
            "    amount, currency, category, description, status, posted_at, created_at) "
            "VALUES (:id, :account_id, :ik, 'manual', :ext_id, :amount, 'USD', 'payroll', "
            "    'forecast seed', 'pending', :posted_at, now())",
            {
                "id": str(uuid4()),
                "account_id": ACCOUNT_ID,
                "ik": f"seed-fc-{uuid4().hex[:8]}",
                "ext_id": f"ext-{uuid4().hex[:8]}",
                "amount": -10000,
                "posted_at": posted.strftime("%Y-%m-%d %H:%M:%S"),
            },
        )

    r = client.post(
        "/forecasts",
        headers=_headers("k-audit-forecast"),
        json={"horizon_days": 90},
    )
    assert r.status_code == 201, f"forecast create failed: {r.text}"
    return r.json()["id"]


# ----------------------------------------------------------------------------
# Parametrized test: one case per state change
# ----------------------------------------------------------------------------
TEST_CASES = [
    # (entity_type,     event_type,                action_fn)
    ("budget",          "budget_created",          _action_create_budget),
    ("transaction",     "transaction_created",      _action_create_transaction),
    ("transaction",     "transaction_reconciled",   _action_reconcile),
    ("close_run",       "close_run_transitioned",   _action_create_close_run),
    ("close_run",       "close_run_finalized",      _action_finalize_close_run),
    ("forecast",        "forecast_created",         _action_create_forecast),
]


@pytest.mark.parametrize("entity_type,event_type,action_fn", TEST_CASES)
def test_audit_event_written_on_state_change(
    entity_type: str,
    event_type: str,
    action_fn,
    client,
    engine,
) -> None:
    """Assert that performing a state-changing action writes the expected AuditEvent.

    This is Sprint 2 required test #14 — a single parametrized test covering
    all major entity state changes in the system.
    """
    # 1. Perform the state-changing action
    entity_id = action_fn(client, engine)

    # 2. Verify the correct audit event was written
    _assert_audit_event(engine, entity_id, entity_type, event_type)
