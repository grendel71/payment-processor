"""Tests for the /metrics Prometheus endpoint — business metrics (Day 8)."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app

# ---------------------------------------------------------------------------
# Fixture helpers for seeding data directly (same pattern as test_reconcile_api.py)
# ---------------------------------------------------------------------------
ACCOUNT_ID = "550e8400-e29b-41d4-a716-446655440001"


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


def _seed_payment(engine, payment_id, amount):
    """Insert a payment row directly into the test DB."""
    from sqlalchemy import text

    with engine.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO payments (id, merchant_id, idempotency_key, amount, "
                "status, version, created_at, updated_at) "
                "VALUES (:id, :merchant_id, :idempotency_key, :amount, "
                "'pending', 1, now(), now())"
            ),
            {
                "id": payment_id,
                "merchant_id": "00000000-0000-0000-0000-000000000001",
                "idempotency_key": f"seed-pmt-{payment_id[:8]}",
                "amount": amount,
            },
        )
        conn.commit()


def _seed_transaction(engine, txn_id, amount, status="pending", posted_at="2026-07-15 00:00:00"):
    """Insert a transaction row directly into the test DB."""
    from sqlalchemy import text

    with engine.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO transactions (id, account_id, idempotency_key, source, "
                "external_id, amount, currency, category, description, status, posted_at, created_at) "
                "VALUES (:id, :account_id, :idempotency_key, 'manual', :external_id, "
                ":amount, 'USD', 'payroll', 'test', :status, :posted_at, now())"
            ),
            {
                "id": txn_id,
                "account_id": ACCOUNT_ID,
                "idempotency_key": f"seed-txn-{txn_id[:8]}",
                "external_id": f"ext-{txn_id[:8]}",
                "amount": amount,
                "status": status,
                "posted_at": posted_at,
            },
        )
        conn.commit()


def _seed_budget(engine, budget_id, period_start="2026-07-01", period_end="2026-07-31"):
    """Insert a budget with one payroll line directly into the test DB."""
    from sqlalchemy import text

    with engine.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO budgets (id, idempotency_key, period_start, period_end, "
                "status, created_at) "
                "VALUES (:id, :ik, :ps, :pe, 'active', now())"
            ),
            {"id": budget_id, "ik": f"seed-bud-{budget_id[:8]}", "ps": period_start, "pe": period_end},
        )
        conn.execute(
            text(
                "INSERT INTO budget_lines (id, budget_id, category, amount_cents, created_at) "
                "VALUES (:id, :budget_id, :category, :amount_cents, now())"
            ),
            {
                "id": str(uuid4()),
                "budget_id": budget_id,
                "category": "payroll",
                "amount_cents": 100_000,
            },
        )
        conn.commit()


# ---------------------------------------------------------------------------
# Autouse fixture: re-seed account after every table truncation
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def seed_account_fixture(engine, truncate_tables):
    """Re-seed the default account after every table truncation."""
    _seed_account(engine)
    yield


# ============================================================================
# Existing tests (baseline)
# ============================================================================


def test_metrics_endpoint_returns_200():
    client = TestClient(app)
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers.get("content-type", "")


def test_metrics_contains_http_requests_total():
    client = TestClient(app)
    client.get("/healthz")
    response = client.get("/metrics")
    assert "http_requests" in response.text


def test_metrics_contains_payments_created_counter():
    client = TestClient(app)
    response = client.get("/metrics")
    assert "payments_created_total" in response.text


def test_payments_counters_exported_before_any_payment(client):
    """Labeled counters must be visible at 0 on a fresh scrape.

    Guards against the labeled-counter pitfall: children only export
    after .labels() is called, so we pre-register them at import.
    """
    resp = client.get("/metrics")
    assert resp.status_code == 200
    text = resp.text
    assert 'payments_created_total{status="pending"}' in text
    assert 'payments_settled_total{outcome="succeeded"}' in text
    assert 'payments_settled_total{outcome="idempotent_replay"}' in text


# ============================================================================
# Day 8 — Zero-state tests: all 5 new business metrics visible
# ============================================================================


def test_all_five_business_metrics_names_present(client):
    """After app import, all 5 business metric names appear in /metrics.

    Labeled counters and the unlabeled counter are pre-registered
    and visible at 0.  The dynamic gauge (close_unmatched_transactions)
    has no pre-registered label values, so only check its HELP/TYPE lines."""
    resp = client.get("/metrics")
    assert resp.status_code == 200
    text = resp.text

    # Counter + labeled: pre-registered, visible at 0
    assert 'transactions_ingested_total{source="manual"}' in text
    assert 'transactions_ingested_total{source="plaid"}' in text
    assert 'transactions_ingested_total{source="payments-api"}' in text

    # Counter, no labels: always visible
    assert "transactions_reconciled_total" in text

    # Counter + labeled
    assert 'close_runs_total{status="finalized"}' in text
    assert 'close_runs_total{status="failed"}' in text

    # Counter + labeled
    assert 'variance_alerts_total{severity="info"}' in text
    assert 'variance_alerts_total{severity="warning"}' in text
    assert 'variance_alerts_total{severity="critical"}' in text

    # Dynamic gauge: HELP/TYPE lines exist even before first write
    assert "close_unmatched_transactions" in text


# ============================================================================
# Day 8 — Action tests: each metric increments/observes after state change
# ============================================================================


def test_transactions_ingested_total_increments_on_create(client, engine):
    """After POST /transactions, transactions_ingested_total{source="manual"} is non-zero."""
    txn_id = str(uuid4())

    r = client.post(
        "/transactions",
        headers={
            "Idempotency-Key": "ik-metrics-txn-1",
            "Content-Type": "application/json",
        },
        json={
            "account_id": ACCOUNT_ID,
            "source": "manual",
            "external_id": f"ext-{txn_id[:8]}",
            "amount": -5000,
            "currency": "USD",
            "category": "software",
            "description": "metric test",
            "posted_at": "2026-07-15T12:00:00",
        },
    )
    assert r.status_code == 201, f"unexpected {r.status_code}: {r.text}"

    resp = client.get("/metrics")
    text = resp.text
    # The line should look like:
    #   transactions_ingested_total{source="manual"} 1.0
    assert 'transactions_ingested_total{source="manual"}' in text
    # Verify the value is NOT zero — find the line and check
    _assert_metric_gt_zero(text, 'transactions_ingested_total{source="manual"}')


def test_transactions_reconciled_total_increments_on_match(client, engine):
    """After POST /reconcile/match, transactions_reconciled_total is non-zero."""
    txn_id = str(uuid4())
    pmt_id = str(uuid4())

    _seed_transaction(engine, txn_id, amount=-450000)
    _seed_payment(engine, pmt_id, amount=450000)

    r = client.post(
        "/reconcile/match",
        headers={
            "Idempotency-Key": "ik-metrics-recon-1",
            "Content-Type": "application/json",
        },
        json={"transaction_id": txn_id, "payment_id": pmt_id},
    )
    assert r.status_code == 200, f"unexpected {r.status_code}: {r.text}"

    resp = client.get("/metrics")
    text = resp.text
    # Unlabeled counter exports as: transactions_reconciled_total <value>
    assert "transactions_reconciled_total" in text
    _assert_metric_gt_zero(text, "transactions_reconciled_total")


def test_close_runs_total_increments_on_create(client, engine):
    """After POST /close/runs, close_runs_total{status="reviewing"} is non-zero.

    A close run with unmatched_count=3 auto-advances through:
      OPEN → RECONCILING → REVIEWING (under threshold)
    Each transition increments the counter for its target status."""
    # Seed at least one transaction so get_unmatched has something to count
    # (unmatched_count will be 1 for this period)
    _seed_transaction(
        engine,
        str(uuid4()),
        amount=-5000,
        status="pending",
        posted_at="2026-08-15 00:00:00",
    )

    r = client.post(
        "/close/runs",
        headers={
            "Idempotency-Key": "ik-metrics-close-1",
            "Content-Type": "application/json",
        },
        json={"period": "2026-08"},
    )
    assert r.status_code == 201, f"unexpected {r.status_code}: {r.text}"

    resp = client.get("/metrics")
    text = resp.text
    # Should have at least reconciling and reviewing transitions
    assert 'close_runs_total{status="reconciling"}' in text
    _assert_metric_gt_zero(text, 'close_runs_total{status="reconciling"}')
    # Under threshold → also reviewing
    _assert_metric_gt_zero(text, 'close_runs_total{status="reviewing"}')


def test_variance_alerts_total_increments_on_analyze(client, engine):
    """After POST /variance/analyze with a critical variance, the counter fires."""
    budget_id = str(uuid4())
    _seed_budget(engine, budget_id)

    # Seed a transaction that creates a critical variance (>25% over budget)
    # budget = 100000, actual = 130000 => 30% variance => CRITICAL
    _seed_transaction(
        engine,
        str(uuid4()),
        amount=-130_000,
        status="pending",
        posted_at="2026-07-15 00:00:00",
    )

    r = client.post(
        "/variance/analyze",
        headers={
            "Idempotency-Key": "ik-metrics-var-1",
            "Content-Type": "application/json",
        },
        json={"budget_id": budget_id},
    )
    assert r.status_code == 200, f"unexpected {r.status_code}: {r.text}"

    resp = client.get("/metrics")
    text = resp.text
    assert 'variance_alerts_total{severity="critical"}' in text
    _assert_metric_gt_zero(text, 'variance_alerts_total{severity="critical"}')


def test_close_unmatched_transactions_gauge_set_on_close_run(client, engine):
    """After POST /close/runs, close_unmatched_transactions{period="..."} reflects the count."""
    # Seed 3 pending transactions in the period so unmatched_count = 3
    for _ in range(3):
        _seed_transaction(
            engine,
            str(uuid4()),
            amount=-5000,
            status="pending",
            posted_at="2026-09-15 00:00:00",
        )

    r = client.post(
        "/close/runs",
        headers={
            "Idempotency-Key": "ik-metrics-gauge-1",
            "Content-Type": "application/json",
        },
        json={"period": "2026-09"},
    )
    assert r.status_code == 201, f"unexpected {r.status_code}: {r.text}"

    resp = client.get("/metrics")
    text = resp.text
    # Gauge value should reflect the unmatched count (3)
    assert 'close_unmatched_transactions{period="2026-09"}' in text
    _assert_metric_equals(text, 'close_unmatched_transactions{period="2026-09"}', 3.0)


# ============================================================================
# Helpers
# ============================================================================


def _find_metric_line(text: str, metric_prefix: str) -> str | None:
    """Find the full line in Prometheus text output matching the given metric prefix."""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(metric_prefix):
            return stripped
    return None


def _assert_metric_gt_zero(text: str, metric_prefix: str) -> None:
    """Assert that the metric exists and its value is > 0."""
    line = _find_metric_line(text, metric_prefix)
    assert line is not None, f"Metric {metric_prefix!r} not found in /metrics output"
    parts = line.split()
    value = float(parts[-1])
    assert value > 0, f"Expected {metric_prefix!r} > 0, got {value}"


def _assert_metric_equals(text: str, metric_prefix: str, expected: float) -> None:
    """Assert that the metric exists and its value equals expected."""
    line = _find_metric_line(text, metric_prefix)
    assert line is not None, f"Metric {metric_prefix!r} not found in /metrics output"
    parts = line.split()
    value = float(parts[-1])
    assert value == expected, f"Expected {metric_prefix!r} == {expected}, got {value}"
