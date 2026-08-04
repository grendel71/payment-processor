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


# ---------------------------------------------------------------------------
# GET /budgets/{id}/variance  —  variance report endpoint
# ---------------------------------------------------------------------------
ACCOUNT_ID = "550e8400-e29b-41d4-a716-446655440001"


@pytest.fixture()
def seed_account_for_variance(engine, truncate_tables):
    """Re-seed the default account after table truncation so transaction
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


def _seed_transactions(engine, txn_records: list[dict]):
    """Insert raw transaction rows via the test engine.

    ``txn_records`` is a list of dicts with keys matching the INSERT below.
    Defaults for most columns are provided; callers only need to specify
    the fields they care about (typically category, amount, posted_at).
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


def test_variance_404_unknown_budget(client):
    """Non-existent budget id returns 404."""
    r = client.get(f"/budgets/{uuid4()}/variance")
    assert r.status_code == 404


def test_variance_two_flagged_categories(client, engine, seed_account_for_variance):
    """Budget with 2 overspent categories: both flagged with correct severity.

    Payroll:  budget=135000000, actual=155250000 → pct=0.15 → WARNING, flagged
    Marketing: budget=15000000, actual=19500000 → pct=0.30 → CRITICAL, flagged
    Software: budget=8000000, actual=8000000 → pct=0.00 → not flagged, severity=null
    """
    # 1. Create budget
    r = _create(client, "k-var-2flag")
    assert r.status_code == 201
    budget_id = r.json()["id"]

    # 2. Seed transactions that overspend two categories
    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "seed-payroll-1",
                "category": "payroll",
                "amount": -155250000,  # outflow, pct_variance=0.15
                "posted_at": "2026-07-15 00:00:00",
            },
            {
                "idempotency_key": "seed-marketing-1",
                "category": "marketing",
                "amount": -19500000,  # outflow, pct_variance=0.30
                "posted_at": "2026-08-01 00:00:00",
            },
            {
                "idempotency_key": "seed-software-1",
                "category": "software",
                "amount": -8000000,  # outflow, exactly at budget
                "posted_at": "2026-09-01 00:00:00",
            },
        ],
    )

    # 3. Call variance endpoint
    r = client.get(f"/budgets/{budget_id}/variance")
    assert r.status_code == 200
    body = r.json()

    # 4. Verify top-level shape
    assert body["budget_id"] == budget_id
    assert isinstance(body["categories"], list)
    assert len(body["categories"]) == 3

    # Index by category for easy assertion
    cats = {c["category"]: c for c in body["categories"]}

    # 5. Payroll: flagged, WARNING
    p = cats["payroll"]
    assert p["flagged"] is True
    assert p["severity"] == "warning"
    assert p["budget_cents"] == 135000000
    assert p["actual_cents"] == 155250000
    # Use pytest.approx for float comparison of pct_variance
    assert p["pct_variance"] == pytest.approx(0.15, abs=0.001)

    # 6. Marketing: flagged, CRITICAL
    m = cats["marketing"]
    assert m["flagged"] is True
    assert m["severity"] == "critical"
    assert m["budget_cents"] == 15000000
    assert m["actual_cents"] == 19500000
    assert m["pct_variance"] == pytest.approx(0.30, abs=0.001)

    # 7. Software: NOT flagged, severity is null
    s = cats["software"]
    assert s["flagged"] is False
    assert s["severity"] is None
    assert s["budget_cents"] == 8000000
    assert s["actual_cents"] == 8000000
    assert s["pct_variance"] == pytest.approx(0.0, abs=0.001)


def test_variance_category_within_threshold(client, engine, seed_account_for_variance):
    """Category at exactly budget (0% variance) is not flagged."""
    r = _create(client, "k-var-threshold")
    assert r.status_code == 201
    budget_id = r.json()["id"]

    # Seed exactly-at-budget transactions for all 3 categories
    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "thresh-payroll",
                "category": "payroll",
                "amount": -135000000,
                "posted_at": "2026-07-15 00:00:00",
            },
            {
                "idempotency_key": "thresh-marketing",
                "category": "marketing",
                "amount": -15000000,
                "posted_at": "2026-07-15 00:00:00",
            },
            {
                "idempotency_key": "thresh-software",
                "category": "software",
                "amount": -8000000,
                "posted_at": "2026-07-15 00:00:00",
            },
        ],
    )

    r = client.get(f"/budgets/{budget_id}/variance")
    assert r.status_code == 200
    body = r.json()
    assert len(body["categories"]) == 3

    for cat in body["categories"]:
        assert cat["flagged"] is False, f"{cat['category']} should not be flagged"
        assert cat["severity"] is None, f"{cat['category']} severity should be null"
        assert cat["pct_variance"] == pytest.approx(0.0, abs=0.001)


def test_variance_response_shape_matches_spec(
    client, engine, seed_account_for_variance
):
    """Every category entry has all 6 required fields with correct types."""
    r = _create(client, "k-var-shape")
    assert r.status_code == 201
    budget_id = r.json()["id"]

    _seed_transactions(
        engine,
        [
            {
                "idempotency_key": "shape-payroll",
                "category": "payroll",
                "amount": -155250000,
                "posted_at": "2026-07-15 00:00:00",
            },
        ],
    )

    r = client.get(f"/budgets/{budget_id}/variance")
    assert r.status_code == 200
    body = r.json()

    assert isinstance(body["budget_id"], str)
    for cat in body["categories"]:
        required_keys = {
            "category",
            "budget_cents",
            "actual_cents",
            "pct_variance",
            "severity",
            "flagged",
        }
        assert required_keys <= set(cat.keys()), f"Missing keys in {cat['category']}"
        assert isinstance(cat["category"], str)
        assert isinstance(cat["budget_cents"], int)
        assert isinstance(cat["actual_cents"], int)
        assert isinstance(cat["pct_variance"], (int, float))
        assert isinstance(cat["flagged"], bool)
        # severity can be None or a string
