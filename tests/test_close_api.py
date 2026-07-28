"""End-to-end API tests for /close routes.

Tests follow the pattern from test_budgets_api.py:
- Fixture helpers for request building
- Tests against real Postgres via FastAPI TestClient
"""

from datetime import datetime, timezone
from uuid import uuid4

import pytest

# Canonical account ID used by seed_account fixture
ACCOUNT = "550e8400-e29b-41d4-a716-446655440001"


@pytest.fixture(autouse=True)
def seed_account(engine, truncate_tables):
    """Re-seed the default account after every table truncation."""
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


def _create_payload(period: str = "2026-07") -> dict:
    """Build a valid close run creation payload."""
    return {"period": period}


def _create_close_run(client, key: str, period: str = "2026-07"):
    """Helper: POST /close/runs with idempotency key."""
    return client.post(
        "/close/runs",
        headers=_headers(key),
        json=_create_payload(period),
    )


def _finalize(client, close_run_id: str, key: str):
    """Helper: POST /close/runs/{id}/finalize with idempotency key."""
    return client.post(
        f"/close/runs/{close_run_id}/finalize",
        headers=_headers(key),
        json={},
    )


# ---------------------------------------------------------------------------
# POST /close/runs — 201 happy path with auto-advance to REVIEWING (low unmatched)
# ---------------------------------------------------------------------------
def test_create_close_run_auto_advances_to_reviewing(client):
    """Close run with low unmatched count auto-advances: OPEN → RECONCILING → REVIEWING."""
    # Setup: create 2 pending transactions in July 2026 (under threshold of 5)
    from app.models.enums import TransactionSource
    
    account_id = ACCOUNT
    for i in range(2):
        client.post(
            "/transactions",
            headers=_headers(f"txn-jul-{i}"),
            json={
                "account_id": account_id,
                "source": TransactionSource.PLAID.value,
                "external_id": f"ext-jul-{i}",
                "amount": -10000,
                "currency": "USD",
                "category": "groceries",
                "description": f"Transaction {i}",
                "posted_at": "2026-07-15T12:00:00Z",
            },
        )
    
    # Act: create close run for July 2026
    r = _create_close_run(client, "k-close-jul", "2026-07")
    
    # Assert
    assert r.status_code == 201
    body = r.json()
    assert body["period"] == "2026-07"
    assert body["status"] == "reviewing"  # auto-advanced (2 < 5)
    assert body["unmatched_count"] == 2
    assert "id" in body
    assert "created_at" in body
    assert body["report_json"] is None  # not finalized yet


# ---------------------------------------------------------------------------
# POST /close/runs — 201 stuck at RECONCILING (high unmatched count)
# ---------------------------------------------------------------------------
def test_create_close_run_stuck_at_reconciling(client):
    """Close run with high unmatched count stops at RECONCILING (doesn't auto-advance to REVIEWING)."""
    # Setup: create 10 pending transactions (exceeds threshold of 5)
    from app.models.enums import TransactionSource
    
    account_id = ACCOUNT
    for i in range(10):
        client.post(
            "/transactions",
            headers=_headers(f"txn-aug-{i}"),
            json={
                "account_id": account_id,
                "source": TransactionSource.PLAID.value,
                "external_id": f"ext-aug-{i}",
                "amount": -5000,
                "currency": "USD",
                "category": "misc",
                "description": f"Transaction {i}",
                "posted_at": "2026-08-10T12:00:00Z",
            },
        )
    
    # Act
    r = _create_close_run(client, "k-close-aug", "2026-08")
    
    # Assert
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "reconciling"  # stuck (10 > 5)
    assert body["unmatched_count"] == 10


# ---------------------------------------------------------------------------
# POST /close/runs — 400 invalid period format
# ---------------------------------------------------------------------------
def test_create_close_run_invalid_period_returns_400(client):
    """Invalid period format returns 400."""
    r = client.post(
        "/close/runs",
        headers=_headers("k-bad-period"),
        json={"period": "2026-13"},  # month 13 invalid
    )
    assert r.status_code == 400
    assert "detail" in r.json()


def test_create_close_run_malformed_period_returns_422(client):
    """Malformed period string returns 422 (Pydantic pattern validation)."""
    r = client.post(
        "/close/runs",
        headers=_headers("k-malformed"),
        json={"period": "202607"},  # missing hyphen
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# POST /close/runs/{id}/finalize — 422 missing idempotency key
# ---------------------------------------------------------------------------
def test_finalize_missing_idempotency_key_returns_422(client):
    """Finalize without Idempotency-Key header returns 422."""
    # Setup: create a close run in REVIEWING status
    r = _create_close_run(client, "k-setup", "2026-09")
    close_run_id = r.json()["id"]
    
    # Act: finalize without header
    r = client.post(f"/close/runs/{close_run_id}/finalize", json={})
    
    # Assert
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# POST /close/runs/{id}/finalize — 404 close run not found
# ---------------------------------------------------------------------------
def test_finalize_close_run_not_found_returns_404(client):
    """Finalize nonexistent close run returns 404."""
    fake_id = str(uuid4())
    r = _finalize(client, fake_id, "k-finalize-404")
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# POST /close/runs/{id}/finalize — 409 blocked when unmatched > threshold (REQUIRED TEST #9)
# ---------------------------------------------------------------------------
def test_finalize_blocked_when_unmatched_exceeds_threshold(client):
    """Cannot finalize a close run stuck at RECONCILING (unmatched > threshold) — returns 409."""
    # Setup: create 10 pending transactions (exceeds threshold of 5)
    from app.models.enums import TransactionSource
    
    account_id = ACCOUNT
    for i in range(10):
        client.post(
            "/transactions",
            headers=_headers(f"txn-oct-{i}"),
            json={
                "account_id": account_id,
                "source": TransactionSource.PLAID.value,
                "external_id": f"ext-oct-{i}",
                "amount": -3000,
                "currency": "USD",
                "category": "misc",
                "description": f"Transaction {i}",
                "posted_at": "2026-10-05T12:00:00Z",
            },
        )
    
    # Create close run (will be stuck at RECONCILING)
    r = _create_close_run(client, "k-close-oct", "2026-10")
    assert r.json()["status"] == "reconciling"
    close_run_id = r.json()["id"]
    
    # Act: attempt finalize
    r = _finalize(client, close_run_id, "k-finalize-oct")
    
    # Assert: 409 (invalid transition from RECONCILING → FINALIZED)
    assert r.status_code == 409
    assert "detail" in r.json()


# ---------------------------------------------------------------------------
# POST /close/runs/{id}/finalize — Idempotent replay (REQUIRED TEST #10)
# ---------------------------------------------------------------------------
def test_finalize_idempotent_replay_returns_same_result(client):
    """Finalize with same key returns identical result (200 replay)."""
    # Setup: create close run with low unmatched count
    r = _create_close_run(client, "k-nov", "2026-11")
    assert r.json()["status"] == "reviewing"  # auto-advanced
    close_run_id = r.json()["id"]
    
    # Act 1: finalize
    r1 = _finalize(client, close_run_id, "k-finalize-nov")
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["status"] == "finalized"
    assert body1["report_json"] is not None
    
    # Act 2: replay with same key
    r2 = _finalize(client, close_run_id, "k-finalize-nov")
    assert r2.status_code == 200
    body2 = r2.json()
    
    # Assert: identical result
    assert body2 == body1


# ---------------------------------------------------------------------------
# POST /close/runs/{id}/finalize — Double finalize (REQUIRED TEST #11 adjusted)
# ---------------------------------------------------------------------------
def test_double_finalize_returns_200_replay(client):
    """Double finalize (different key) returns 200 replay (already finalized)."""
    # Setup: create and finalize a close run
    r = _create_close_run(client, "k-dec", "2026-12")
    close_run_id = r.json()["id"]
    
    r1 = _finalize(client, close_run_id, "k-finalize-dec-1")
    assert r1.status_code == 200
    assert r1.json()["status"] == "finalized"
    
    # Act: finalize again with DIFFERENT key
    r2 = _finalize(client, close_run_id, "k-finalize-dec-2")
    
    # Assert: 200 replay (same result — close run is already finalized)
    assert r2.status_code == 200
    assert r2.json()["status"] == "finalized"
    assert r2.json()["report_json"] == r1.json()["report_json"]


# ---------------------------------------------------------------------------
# POST /close/runs/{id}/finalize — Full lifecycle with report_json verification
# ---------------------------------------------------------------------------
def test_finalize_full_lifecycle_with_report_totals(client):
    """Full lifecycle: create → finalize → verify report_json totals are correct."""
    # Setup: create transactions with known inflow/outflow
    from app.models.enums import TransactionSource
    
    account_id = ACCOUNT
    
    # 3 inflows (positive amounts): +10000, +20000, +15000 = 45000 total
    for i, amt in enumerate([10000, 20000, 15000]):
        client.post(
            "/transactions",
            headers=_headers(f"txn-jan-in-{i}"),
            json={
                "account_id": account_id,
                "source": TransactionSource.PLAID.value,
                "external_id": f"ext-jan-in-{i}",
                "amount": amt,
                "currency": "USD",
                "category": "income",
                "description": f"Inflow {i}",
                "posted_at": "2026-01-20T12:00:00Z",
            },
        )
    
    # 2 outflows (negative amounts): -5000, -8000 = 13000 total absolute value
    for i, amt in enumerate([-5000, -8000]):
        client.post(
            "/transactions",
            headers=_headers(f"txn-jan-out-{i}"),
            json={
                "account_id": account_id,
                "source": TransactionSource.PLAID.value,
                "external_id": f"ext-jan-out-{i}",
                "amount": amt,
                "currency": "USD",
                "category": "expense",
                "description": f"Outflow {i}",
                "posted_at": "2026-01-15T12:00:00Z",
            },
        )
    
    # Act: create close run (5 pending < 5 threshold, so auto-advances to REVIEWING)
    r = _create_close_run(client, "k-jan", "2026-01")
    assert r.json()["status"] == "reviewing"
    close_run_id = r.json()["id"]
    
    # Finalize
    r = _finalize(client, close_run_id, "k-finalize-jan")
    assert r.status_code == 200
    body = r.json()
    
    # Assert: report_json has correct totals
    assert body["status"] == "finalized"
    report = body["report_json"]
    assert report is not None
    assert report["total_inflow_cents"] == 45000
    assert report["total_outflow_cents"] == 13000
    assert "narrative" in report
    assert "January close completed" in report["narrative"]


# ---------------------------------------------------------------------------
# GET /close/runs/{id} — 200 and 404
# ---------------------------------------------------------------------------
def test_get_close_run_returns_200(client):
    """GET /close/runs/{id} returns the close run."""
    r = _create_close_run(client, "k-feb", "2026-02")
    close_run_id = r.json()["id"]
    
    r = client.get(f"/close/runs/{close_run_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == close_run_id
    assert body["period"] == "2026-02"


def test_get_close_run_not_found_returns_404(client):
    """GET /close/runs/{id} returns 404 if not found."""
    fake_id = str(uuid4())
    r = client.get(f"/close/runs/{fake_id}")
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# GET /close/runs?period=YYYY-MM — list by period
# ---------------------------------------------------------------------------
def test_list_close_runs_by_period(client):
    """GET /close/runs?period=YYYY-MM returns close runs for that period."""
    # Create close runs for different periods
    _create_close_run(client, "k-mar", "2026-03")
    _create_close_run(client, "k-apr", "2026-04")
    
    # Query for March
    r = client.get("/close/runs?period=2026-03")
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 1
    assert body[0]["period"] == "2026-03"
