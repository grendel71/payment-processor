"""End-to-end API tests for POST /variance/analyze.

Mirrors the fixture and header style from test_budgets_api.py.
Tests hit the real HTTP layer and query the real DB for AuditEvent rows.
"""

import pytest
from uuid import uuid4


def _headers(key: str) -> dict[str, str]:
    return {"Idempotency-Key": key, "Content-Type": "application/json"}


def _create_budget(client, key: str, **overrides):
    """Create a budget via the API, returning the JSON body from 201."""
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
    r = client.post("/budgets", headers=_headers(key), json=data)
    assert r.status_code == 201, f"unexpected status {r.status_code}: {r.text}"
    return r.json()


# ---------------------------------------------------------------------------
# Seed helpers (mirror test_budgets_api.py)
# ---------------------------------------------------------------------------
ACCOUNT_ID = "550e8400-e29b-41d4-a716-446655440001"


@pytest.fixture()
def seed_account_for_variance(engine, truncate_tables):
    """Re-seed the default account after table truncation."""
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


def _seed_transactions(engine, txn_records: list[dict]):
    """Insert raw transaction rows via the test engine.

    Same pattern as test_budgets_api.py._seed_transactions.
    """
    from datetime import datetime, timezone
    from uuid import uuid4
    from sqlalchemy import text

    with engine.connect() as conn:
        for rec in txn_records:
            rec.setdefault("id", str(uuid4()))
            rec.setdefault("account_id", ACCOUNT_ID)
            rec.setdefault("idempotency_key", f"seed-{uuid4().hex[:8]}")
            rec.setdefault("source", "manual")
            rec.setdefault("external_id", f"ext-{uuid4().hex[:8]}")
            rec.setdefault("amount", 0)
            rec.setdefault("currency", "USD")
            rec.setdefault("category", "uncategorised")
            rec.setdefault("description", "variance test seed")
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


# ---------------------------------------------------------------------------
# POST /variance/analyze  —  happy path: hypothesis generated per flagged category
# ---------------------------------------------------------------------------
def test_analyze_hypothesis_per_flagged_category(
    client, engine, seed_account_for_variance
):
    """Each flagged category gets a hypothesis; unflagged categories get none."""
    budget = _create_budget(client, "k-analyze-1")
    budget_id = budget["id"]

    # Seed transactions:
    # - payroll overspent (pct=0.15 → WARNING, flagged)
    # - marketing at budget → not flagged
    # - software has budget but no transactions → 100% variance → CRITICAL, flagged
    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "seed-p1",
                "category": "payroll",
                "amount": -100000000,
                "description": "Regular payroll run",
                "posted_at": "2026-07-01 00:00:00",
            },
            {
                "idempotency_key": "seed-p2",
                "category": "payroll",
                "amount": -55250000,
                "description": "Overtime payments",
                "posted_at": "2026-07-15 00:00:00",
            },
            {
                "idempotency_key": "seed-m1",
                "category": "marketing",
                "amount": -15000000,  # exactly at budget
                "posted_at": "2026-08-01 00:00:00",
            },
        ],
    )

    r = client.post(
        "/variance/analyze",
        headers=_headers("k-analyze-1"),
        json={"budget_id": budget_id},
    )
    assert r.status_code == 200
    body = r.json()
    assert "alerts" in body
    assert isinstance(body["alerts"], list)

    # Two flagged categories: payroll (overspent) + software (no transactions)
    assert len(body["alerts"]) == 2

    alerts_by_cat = {a["category"]: a for a in body["alerts"]}
    assert "payroll" in alerts_by_cat
    assert alerts_by_cat["payroll"]["severity"] == "warning"
    payroll_hyp = alerts_by_cat["payroll"]["hypothesis"]
    assert "payroll" in payroll_hyp.lower()
    assert "15" in payroll_hyp.lower() or "July" in payroll_hyp.lower()
    assert "underspent" not in payroll_hyp.lower()  # it's overspent, not underspent

    assert "software" in alerts_by_cat
    assert alerts_by_cat["software"]["severity"] == "critical"
    sw_hyp = alerts_by_cat["software"]["hypothesis"]
    assert "software" in sw_hyp.lower()
    assert "underspent" in sw_hyp.lower()  # no transactions → actual < budget
    assert "no outflow" in sw_hyp.lower()


def test_analyze_audit_event_written_per_flag(
    client, engine, seed_account_for_variance
):
    """Each flagged category writes one AuditEvent with event_type='variance_analysis'."""
    from sqlalchemy import text

    budget = _create_budget(client, "k-analyze-audit")
    budget_id = budget["id"]

    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "audit-payroll",
                "category": "payroll",
                "amount": -155250000,  # 15% over → WARNING
                "posted_at": "2026-07-15 00:00:00",
            },
            {
                "idempotency_key": "audit-marketing",
                "category": "marketing",
                "amount": -19500000,  # 30% over → CRITICAL
                "posted_at": "2026-08-01 00:00:00",
            },
        ],
    )

    r = client.post(
        "/variance/analyze",
        headers=_headers("k-analyze-audit"),
        json={"budget_id": budget_id},
    )
    assert r.status_code == 200

    # Query audit events directly
    from app import db as db_module

    with db_module.SessionLocal() as db:
        rows = db.execute(
            text(
                "SELECT event_type, entity_type, entity_id::text, payload "
                "FROM audit_events "
                "WHERE event_type = 'variance_analysis' "
                "AND entity_type = 'budget' "
                "AND entity_id = :eid "
                "ORDER BY created_at"
            ),
            {"eid": budget_id},
        ).fetchall()

    assert len(rows) == 3  # one per flagged category (payroll, marketing, software)

    payloads_by_category = {}
    for row in rows:
        assert row.entity_type == "budget"
        assert row.event_type == "variance_analysis"
        p = row.payload
        assert "category" in p
        assert "severity" in p
        assert "hypothesis" in p
        assert isinstance(p["hypothesis"], str)
        assert len(p["hypothesis"]) > 20  # sensible length
        payloads_by_category[p["category"]] = p

    assert "payroll" in payloads_by_category
    assert "marketing" in payloads_by_category
    assert payloads_by_category["payroll"]["severity"] == "warning"
    assert payloads_by_category["marketing"]["severity"] == "critical"


# ---------------------------------------------------------------------------
# 404 unknown budget
# ---------------------------------------------------------------------------
def test_analyze_404_unknown_budget(client):
    """Non-existent budget id returns 404."""
    r = client.post(
        "/variance/analyze",
        headers=_headers("k-404-test"),
        json={"budget_id": str(uuid4())},
    )
    assert r.status_code == 404
    assert "detail" in r.json()


def test_analyze_404_budget_has_no_lines(client, engine, seed_account_for_variance):
    """Budget with no seeded transactions for a flagged category still works,
    but truly non-existent budget returns 404."""
    r = client.post(
        "/variance/analyze",
        headers=_headers("k-no-budget-404"),
        json={"budget_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Idempotency: same key, same body → 200 replay, no duplicate AuditEvents
# ---------------------------------------------------------------------------
def test_idempotent_replay_same_key_same_body_returns_200(
    client, engine, seed_account_for_variance
):
    """Same idempotency key + same body returns 200 without creating duplicate AuditEvent rows."""
    budget = _create_budget(client, "k-idem-replay")
    budget_id = budget["id"]

    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "seed-rp-payroll",
                "category": "payroll",
                "amount": -155250000,
                "posted_at": "2026-07-15 00:00:00",
            },
        ],
    )

    # First call
    key = "k-analyze-replay-1"
    r1 = client.post(
        "/variance/analyze",
        headers=_headers(key),
        json={"budget_id": budget_id},
    )
    assert r1.status_code == 200
    alerts1 = r1.json()["alerts"]

    # Second call — same key, same body
    r2 = client.post(
        "/variance/analyze",
        headers=_headers(key),
        json={"budget_id": budget_id},
    )
    assert r2.status_code == 200
    alerts2 = r2.json()["alerts"]
    assert alerts2 == alerts1

    # Verify no duplicate AuditEvent rows were created
    from sqlalchemy import text
    from app import db as db_module

    with db_module.SessionLocal() as db:
        count = db.execute(
            text(
                "SELECT COUNT(*) FROM audit_events "
                "WHERE event_type = 'variance_analysis' "
                "AND entity_id = :eid"
            ),
            {"eid": budget_id},
        ).scalar()

    # 3 flagged categories (payroll, marketing, software — software has no txns)
    assert count == 3


# ---------------------------------------------------------------------------
# Idempotency: same key, different body (different budget_id) → 409
# ---------------------------------------------------------------------------
def test_idempotent_replay_same_key_different_body_returns_409(
    client, engine, seed_account_for_variance
):
    """Same idempotency key with different budget_id returns 409 Conflict."""
    budget1 = _create_budget(client, "k-idem-conflict-1")
    budget2 = _create_budget(
        client,
        "k-idem-conflict-2",
        period_start="2026-10-01",
        period_end="2026-12-31",
    )

    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "seed-cf-payroll",
                "category": "payroll",
                "amount": -155250000,
                "posted_at": "2026-10-15 00:00:00",
            },
        ],
    )

    key = "k-analyze-conflict"
    r1 = client.post(
        "/variance/analyze",
        headers=_headers(key),
        json={"budget_id": budget1["id"]},
    )
    assert r1.status_code == 200

    r2 = client.post(
        "/variance/analyze",
        headers=_headers(key),
        json={"budget_id": budget2["id"]},
    )
    assert r2.status_code == 409
    assert "detail" in r2.json()


# ---------------------------------------------------------------------------
# Missing Idempotency-Key → 422
# ---------------------------------------------------------------------------
def test_analyze_missing_idempotency_key_returns_422(
    client, engine, seed_account_for_variance
):
    """POST without Idempotency-Key header returns 422."""
    budget = _create_budget(client, "k-no-key")
    r = client.post(
        "/variance/analyze",
        headers={"Content-Type": "application/json"},
        json={"budget_id": budget["id"]},
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# Response shape
# ---------------------------------------------------------------------------
def test_analyze_response_shape_matches_spec(client, engine, seed_account_for_variance):
    """Every alert entry has category, severity, hypothesis with correct types."""
    budget = _create_budget(client, "k-shape")
    budget_id = budget["id"]

    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "shape-pay",
                "category": "payroll",
                "amount": -155250000,
                "posted_at": "2026-07-15 00:00:00",
            },
            {
                "idempotency_key": "shape-mkt",
                "category": "marketing",
                "amount": -19500000,
                "posted_at": "2026-08-01 00:00:00",
            },
            # software has no transactions → flagged critical (underspent)
        ],
    )

    r = client.post(
        "/variance/analyze",
        headers=_headers("k-shape"),
        json={"budget_id": budget_id},
    )
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["alerts"], list)
    assert len(body["alerts"]) == 3  # all 3 categories flagged (software has 0 actuals)

    for alert in body["alerts"]:
        required_keys = {"category", "severity", "hypothesis"}
        assert required_keys <= set(alert.keys()), f"Missing keys in alert: {alert}"
        assert isinstance(alert["category"], str)
        assert isinstance(alert["severity"], str)
        assert isinstance(alert["hypothesis"], str)
        assert len(alert["hypothesis"]) > 10


# ---------------------------------------------------------------------------
# No flagged categories → empty alerts
# ---------------------------------------------------------------------------
def test_analyze_no_flagged_categories_returns_empty_alerts(
    client, engine, seed_account_for_variance
):
    """If no categories exceed threshold, alerts list is empty."""
    budget = _create_budget(client, "k-no-flag")
    budget_id = budget["id"]

    # Seed transactions exactly at budget
    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "nf-payroll",
                "category": "payroll",
                "amount": -135000000,  # exactly at budget
                "posted_at": "2026-07-15 00:00:00",
            },
            {
                "idempotency_key": "nf-marketing",
                "category": "marketing",
                "amount": -15000000,
                "posted_at": "2026-07-15 00:00:00",
            },
            {
                "idempotency_key": "nf-software",
                "category": "software",
                "amount": -8000000,
                "posted_at": "2026-07-15 00:00:00",
            },
        ],
    )

    r = client.post(
        "/variance/analyze",
        headers=_headers("k-no-flag"),
        json={"budget_id": budget_id},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["alerts"] == []


# ---------------------------------------------------------------------------
# Hypothesis cites top transactions
# ---------------------------------------------------------------------------
def test_hypothesis_cites_top_3_transactions(client, engine, seed_account_for_variance):
    """Hypothesis text references the highest-value outflow transactions."""
    budget = _create_budget(
        client,
        "k-top-txn",
        lines=[
            {"category": "payroll", "amount_cents": 100000},  # small budget
        ],
    )
    budget_id = budget["id"]

    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "top-1",
                "category": "payroll",
                "amount": -50000,
                "description": "Largest txn",
                "posted_at": "2026-07-15 00:00:00",
            },
            {
                "idempotency_key": "top-2",
                "category": "payroll",
                "amount": -40000,
                "description": "Second largest",
                "posted_at": "2026-07-16 00:00:00",
            },
            {
                "idempotency_key": "top-3",
                "category": "payroll",
                "amount": -30000,
                "description": "Third largest",
                "posted_at": "2026-07-17 00:00:00",
            },
            {
                "idempotency_key": "top-4",
                "category": "payroll",
                "amount": -10000,
                "description": "Smallest — should not be cited",
                "posted_at": "2026-07-18 00:00:00",
            },
        ],
    )

    r = client.post(
        "/variance/analyze",
        headers=_headers("k-top-txn"),
        json={"budget_id": budget_id},
    )
    assert r.status_code == 200
    hypothesis = r.json()["alerts"][0]["hypothesis"]

    # The hypothesis should mention the top transactions but NOT the 4th small one
    assert (
        "Jul 15" in hypothesis or "07-15" in hypothesis or "2026-07-15" in hypothesis
    ), f"Expected top transaction Jul 15 to be cited in: {hypothesis}"
    assert (
        "Jul 16" in hypothesis or "07-16" in hypothesis or "2026-07-16" in hypothesis
    ), f"Expected second transaction Jul 16 to be cited in: {hypothesis}"
    assert (
        "Jul 17" in hypothesis or "07-17" in hypothesis or "2026-07-17" in hypothesis
    ), f"Expected third transaction Jul 17 to be cited in: {hypothesis}"
    assert "Jul 18" not in hypothesis, (
        f"4th transaction should NOT be cited, but found 'Jul 18' in: {hypothesis}"
    )


# ---------------------------------------------------------------------------
# Hypothesis includes recurring/new note
# ---------------------------------------------------------------------------
def test_hypothesis_recurring_vs_isolated(client, engine, seed_account_for_variance):
    """Recurring when 3+ transactions; isolated/one-time when 1-2."""
    budget = _create_budget(
        client,
        "k-recurring",
        lines=[{"category": "payroll", "amount_cents": 100000}],
    )
    budget_id = budget["id"]

    # Case A: 2 transactions → isolated / one-time
    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "rec-a-1",
                "category": "payroll",
                "amount": -70000,
                "posted_at": "2026-07-01 00:00:00",
            },
            {
                "idempotency_key": "rec-a-2",
                "category": "payroll",
                "amount": -70000,
                "posted_at": "2026-07-02 00:00:00",
            },
        ],
    )

    r = client.post(
        "/variance/analyze",
        headers=_headers("k-iso-test"),
        json={"budget_id": budget_id},
    )
    assert r.status_code == 200
    hypothesis_isolated = r.json()["alerts"][0]["hypothesis"]
    assert (
        "isolated" in hypothesis_isolated.lower()
        or "one-time" in hypothesis_isolated.lower()
    ), f"Expected isolated/one-time in hypothesis but got: {hypothesis_isolated}"

    # Case B: add 2 more transactions so total = 4 → recurring
    # (budget was already analyzed, so for the next case, create a new budget)
    budget2 = _create_budget(
        client,
        "k-recurring-2",
        period_start="2026-10-01",
        period_end="2026-12-31",
        lines=[{"category": "payroll", "amount_cents": 100000}],
    )
    budget_id2 = budget2["id"]

    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "rec-b-1",
                "category": "payroll",
                "amount": -25000,
                "posted_at": "2026-10-01 00:00:00",
            },
            {
                "idempotency_key": "rec-b-2",
                "category": "payroll",
                "amount": -25000,
                "posted_at": "2026-10-02 00:00:00",
            },
            {
                "idempotency_key": "rec-b-3",
                "category": "payroll",
                "amount": -25000,
                "posted_at": "2026-10-03 00:00:00",
            },
            {
                "idempotency_key": "rec-b-4",
                "category": "payroll",
                "amount": -36000,  # 111000 total vs 100000 budget → pct=0.11 > 0.10 → flagged
                "posted_at": "2026-10-04 00:00:00",
            },
        ],
    )

    r2 = client.post(
        "/variance/analyze",
        headers=_headers("k-rec-test"),
        json={"budget_id": budget_id2},
    )
    assert r2.status_code == 200
    hypothesis_recurring = r2.json()["alerts"][0]["hypothesis"]
    assert "recurring" in hypothesis_recurring.lower(), (
        f"Expected 'recurring' in hypothesis but got: {hypothesis_recurring}"
    )
