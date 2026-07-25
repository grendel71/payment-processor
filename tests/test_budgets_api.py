"""End-to-end API tests for /budgets routes.

Tests follow the pattern from test_transactions_api.py:
- Fixture helpers for request building
- Tests against real Postgres via FastAPI TestClient
"""

import pytest
from uuid import uuid4


def _headers(key: str) -> dict[str, str]:
    return {"Idempotency-Key": key, "Content-Type": "application/json"}


def _create_payload(**overrides):
    """Build a valid budget creation payload, allowing overrides for individual tests."""
    data = {
        "period_start": "2026-07-01",
        "period_end": "2026-09-30",
        "lines": [
            {"category": "payroll", "amount_cents": 135000000},
            {"category": "marketing", "amount_cents": 15000000},
            {"category": "software", "amount_cents": 8000000},
        ],
    }
    data.update(overrides)
    return data


def _create(client, key: str, **overrides):
    return client.post(
        "/budgets",
        headers=_headers(key),
        json=_create_payload(**overrides),
    )


# ---------------------------------------------------------------------------
# POST /budgets  —  201 happy path with lines
# ---------------------------------------------------------------------------
def test_create_budget_201(client):
    """Happy path: creates a budget with lines and returns 201."""
    r = _create(client, "k-budget-1")
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "active"
    assert body["period_start"] == "2026-07-01"
    assert body["period_end"] == "2026-09-30"
    assert len(body["lines"]) == 3
    categories = {line["category"] for line in body["lines"]}
    assert categories == {"payroll", "marketing", "software"}
    assert body["lines"][0]["amount_cents"] == 135000000
    assert "id" in body
    assert "created_at" in body


# ---------------------------------------------------------------------------
# POST /budgets  —  400 inverted period
# ---------------------------------------------------------------------------
def test_create_budget_inverted_period_returns_400(client):
    """period_end before period_start returns 400 Bad Request."""
    r = _create(
        client,
        "k-inv-period",
        period_start="2026-09-30",
        period_end="2026-07-01",
    )
    assert r.status_code == 400
    assert "detail" in r.json()


# ---------------------------------------------------------------------------
# POST /budgets  —  422 non-positive line amount
# ---------------------------------------------------------------------------
def test_create_budget_zero_amount_returns_422(client):
    """A line with amount_cents=0 returns 422 Validation Error."""
    r = _create(
        client,
        "k-zero-amount",
        lines=[{"category": "payroll", "amount_cents": 0}],
    )
    assert r.status_code == 422


def test_create_budget_negative_amount_returns_422(client):
    """A line with negative amount_cents returns 422 Validation Error."""
    r = _create(
        client,
        "k-neg-amount",
        lines=[{"category": "payroll", "amount_cents": -100}],
    )
    assert r.status_code == 422


def test_create_budget_empty_lines_returns_422(client):
    """Empty lines list returns 422 Validation Error."""
    r = _create(client, "k-empty", lines=[])
    assert r.status_code == 422


def test_create_budget_duplicate_categories_returns_422(client):
    """Two lines with the same category returns 422 Validation Error."""
    r = _create(
        client,
        "k-dup-cat",
        lines=[
            {"category": "payroll", "amount_cents": 100000},
            {"category": "payroll", "amount_cents": 50000},
        ],
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# POST /budgets  —  409 duplicate period
# ---------------------------------------------------------------------------
def test_create_budget_duplicate_period_returns_409(client):
    """Exact same (period_start, period_end) pair returns 409 Conflict."""
    r1 = _create(client, "k-dup-1")
    assert r1.status_code == 201

    r2 = _create(client, "k-dup-2")
    assert r2.status_code == 409
    assert "detail" in r2.json()


# ---------------------------------------------------------------------------
# POST /budgets  —  idempotent replay
# ---------------------------------------------------------------------------
def test_idempotent_replay_same_key_same_body_returns_200(client):
    """Same idempotency key with identical body returns 200 + existing budget."""
    key = "k-idem-same"
    r1 = _create(client, key)
    assert r1.status_code == 201
    body1 = r1.json()

    r2 = _create(client, key)
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["id"] == body1["id"]
    assert body2["period_start"] == body1["period_start"]
    assert body2["period_end"] == body1["period_end"]


def test_idempotent_replay_same_key_different_body_returns_409(client):
    """Same idempotency key with different payload returns 409 Conflict."""
    key = "k-idem-diff"
    r1 = _create(client, key)
    assert r1.status_code == 201

    r2 = _create(
        client,
        key,
        period_start="2026-10-01",
        period_end="2026-12-31",
    )
    assert r2.status_code == 409
    assert "detail" in r2.json()


# ---------------------------------------------------------------------------
# GET /budgets/{id}  —  200 + 404
# ---------------------------------------------------------------------------
def test_get_budget_200(client):
    """Retrieve a created budget by id returns 200."""
    r1 = _create(client, "k-get-1")
    budget_id = r1.json()["id"]
    r2 = client.get(f"/budgets/{budget_id}")
    assert r2.status_code == 200
    assert r2.json()["id"] == budget_id


def test_get_budget_not_found_404(client):
    """Non-existent budget id returns 404."""
    r = client.get(f"/budgets/{uuid4()}")
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# POST /budgets  —  missing idempotency key
# ---------------------------------------------------------------------------
def test_create_budget_missing_idempotency_key_returns_422(client):
    """POST without Idempotency-Key header returns 422."""
    r = client.post(
        "/budgets",
        headers={"Content-Type": "application/json"},
        json=_create_payload(),
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# POST /budgets  —  overlapping period detection (not just exact match)
# ---------------------------------------------------------------------------
def test_create_budget_overlapping_period_returns_409(client):
    """Two budgets with genuinely overlapping but non-identical periods return 409.

    Jul 1–Sep 30 and Aug 1–Oct 31 overlap in Aug–Sep — second create must fail.
    """
    r1 = _create(client, "k-overlap-1")
    assert r1.status_code == 201

    r2 = _create(
        client,
        "k-overlap-2",
        period_start="2026-08-01",
        period_end="2026-10-31",
    )
    assert r2.status_code == 409
    assert "detail" in r2.json()


def test_create_budget_non_overlapping_period_returns_201(client):
    """Two budgets with non-overlapping periods both succeed (boundary check).

    Jul 1–Jul 31 and Aug 1–Aug 31 are adjacent but non-overlapping.
    """
    r1 = _create(
        client,
        "k-non-overlap-1",
        period_start="2026-07-01",
        period_end="2026-07-31",
    )
    assert r1.status_code == 201

    r2 = _create(
        client,
        "k-non-overlap-2",
        period_start="2026-08-01",
        period_end="2026-08-31",
    )
    assert r2.status_code == 201


# ---------------------------------------------------------------------------
# Audit event correctness
# ---------------------------------------------------------------------------
def test_budget_creation_writes_correct_audit_event_type(client):
    """Creating a budget writes an audit event with event_type='budget_created'.

    Verifies the fix to AuditEventRepository.create_generic() so that
    event_type is actually stored (not hardcoded to 'payment_created').
    """
    from sqlalchemy import text

    r = _create(client, "k-audit-1")
    assert r.status_code == 201
    budget_id = r.json()["id"]

    # Query the audit_events table directly via the test engine
    # (the client fixture has already monkeypatched app.db to use the test engine)
    from app import db as db_module
    with db_module.SessionLocal() as db:
        row = db.execute(
            text(
                "SELECT event_type, entity_type, entity_id::text "
                "FROM audit_events "
                "WHERE entity_id = :eid "
                "ORDER BY created_at DESC LIMIT 1"
            ),
            {"eid": budget_id},
        ).fetchone()

    assert row is not None, "expected audit event for budget creation"
    assert row.event_type == "budget_created", (
        f"expected 'budget_created', got {row.event_type!r}"
    )
    assert row.entity_type == "budget"
