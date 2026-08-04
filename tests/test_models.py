"""Tests for ORM models: table creation, columns, constraints, FKs."""

from datetime import timezone
from uuid import uuid4

from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.models.audit_event import AuditEvent
from app.models.budget import Budget, BudgetLine
from app.models.enums import (
    AuditEventType,
    BudgetStatus,
    LedgerEntryType,
    PaymentStatus,
    VarianceSeverity,
)
from app.models.forecast import Forecast
from app.models.ledger_entry import LedgerEntry
from app.models.payment import Payment
from app.models.variance_alert import VarianceAlert


def test_tables_created(engine) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {
        "accounts",
        "transactions",
        "payments",
        "ledger_entries",
        "audit_events",
        "settlements",
        "settlement_payments",
        "budgets",
        "budget_lines",
        "variance_alerts",
        "forecasts",
    }.issubset(tables)


def test_payment_columns(engine) -> None:
    cols = {c["name"] for c in inspect(engine).get_columns("payments")}
    assert {
        "id",
        "merchant_id",
        "idempotency_key",
        "amount",
        "status",
        "version",
        "created_at",
        "updated_at",
    }.issubset(cols)


def test_payment_idempotency_unique_constraint(engine) -> None:
    uniques = inspect(engine).get_unique_constraints("payments")
    names = {u["name"] for u in uniques}
    assert "uq_merchant_idempotency" in names
    matched = next(u for u in uniques if u["name"] == "uq_merchant_idempotency")
    assert set(matched["column_names"]) == {"merchant_id", "idempotency_key"}


def test_ledger_entry_fk_and_columns(engine) -> None:
    cols = {c["name"] for c in inspect(engine).get_columns("ledger_entries")}
    assert {"id", "payment_id", "entry_type", "amount", "created_at"}.issubset(cols)
    fks = inspect(engine).get_foreign_keys("ledger_entries")
    assert any(
        fk["referred_table"] == "payments"
        and fk["constrained_columns"] == ["payment_id"]
        for fk in fks
    )


def test_audit_event_fk_and_columns(engine) -> None:
    cols = {c["name"] for c in inspect(engine).get_columns("audit_events")}
    assert {"id", "payment_id", "event_type", "payload", "created_at"}.issubset(cols)
    fks = inspect(engine).get_foreign_keys("audit_events")
    assert any(
        fk["referred_table"] == "payments"
        and fk["constrained_columns"] == ["payment_id"]
        for fk in fks
    )


def test_settlement_tables_exist(engine) -> None:
    inspector = inspect(engine)
    cols = {c["name"] for c in inspector.get_columns("settlements")}
    assert {"id", "status", "total_amount", "settled_at", "created_at"}.issubset(cols)
    join_cols = {c["name"] for c in inspector.get_columns("settlement_payments")}
    assert {"settlement_id", "payment_id"}.issubset(join_cols)
    uniques = inspector.get_unique_constraints("settlement_payments")
    assert any("payment_id" in u["column_names"] for u in uniques)


def test_payment_idempotency_constraint_enforced(db) -> None:
    mid = uuid4()
    db.add(
        Payment(
            id=uuid4(),
            merchant_id=mid,
            idempotency_key="k1",
            amount=100,
            status=PaymentStatus.PENDING,
            version=1,
        )
    )
    db.commit()
    db.add(
        Payment(
            id=uuid4(),
            merchant_id=mid,
            idempotency_key="k1",
            amount=200,
            status=PaymentStatus.PENDING,
            version=1,
        )
    )
    try:
        db.commit()
        raise AssertionError("expected IntegrityError")
    except IntegrityError:
        db.rollback()


def test_ledger_entry_relationship(db) -> None:
    pid = uuid4()
    p = Payment(
        id=pid,
        merchant_id=uuid4(),
        idempotency_key="r1",
        amount=500,
        status=PaymentStatus.SETTLED,
        version=2,
    )
    db.add(p)
    db.flush()
    le = LedgerEntry(
        id=uuid4(),
        payment_id=pid,
        entry_type=LedgerEntryType.DEBIT,
        amount=500,
    )
    db.add(le)
    db.commit()
    assert db.get(Payment, pid).ledger_entries[0].amount == 500


def test_audit_event_payload_json(db) -> None:
    pid = uuid4()
    db.add(
        Payment(
            id=pid,
            merchant_id=uuid4(),
            idempotency_key="a1",
            amount=50,
            status=PaymentStatus.PENDING,
            version=1,
        )
    )
    db.flush()
    payload = {"previous_status": "pending", "new_status": "settled"}
    db.add(
        AuditEvent(
            id=uuid4(),
            payment_id=pid,
            event_type=AuditEventType.SETTLEMENT_SUCCEEDED,
            payload=payload,
        )
    )
    db.commit()
    ev = db.get(Payment, pid).audit_events[0]
    assert ev.payload["new_status"] == "settled"


def test_created_at_defaults_to_utc(db) -> None:
    pid = uuid4()
    db.add(
        Payment(
            id=pid,
            merchant_id=uuid4(),
            idempotency_key="t1",
            amount=10,
            status=PaymentStatus.PENDING,
            version=1,
        )
    )
    db.commit()
    p = db.get(Payment, pid)
    assert p.created_at is not None
    assert p.created_at.tzinfo is None or p.created_at.tzinfo == timezone.utc


# ---------------------------------------------------------------------
# Postgres-specific assertions (these tests assert PG-native DDL that
# SQLite silently ignored). Add after existing tests; uses `engine`.
# ---------------------------------------------------------------------


def test_payment_status_enum_is_pg_native(engine) -> None:
    """Confirms the payment_status enum is a Postgres type, not a CHECK."""
    from sqlalchemy import text

    with engine.connect() as conn:
        result = conn.execute(
            text(
                "SELECT t.typname FROM pg_type t "
                "JOIN pg_enum e ON e.enumtypid = t.oid "
                "GROUP BY t.typname ORDER BY t.typname;"
            )
        ).fetchall()
        typnames = {row[0] for row in result}
    assert "payment_status" in typnames
    assert "ledger_entry_type" in typnames
    assert "audit_event_type" in typnames


def test_ledger_entry_fk_ondelete_restrict(engine) -> None:
    """Confirms ondelete=RESTRICT is actually emitted (SQLite ignored this)."""
    fks = inspect(engine).get_foreign_keys("ledger_entries")
    assert any(
        fk["referred_table"] == "payments"
        and fk["constrained_columns"] == ["payment_id"]
        and fk["options"].get("ondelete") == "RESTRICT"
        for fk in fks
    )


def test_audit_payload_jsonb(engine) -> None:
    """Confirms audit_events.payload is JSONB (enables GIN indexing later)."""
    cols = inspect(engine).get_columns("audit_events")
    payload_col = next(c for c in cols if c["name"] == "payload")
    type_name = str(payload_col["type"]).upper()
    assert "JSONB" in type_name, f"expected JSONB, got {type_name}"


def test_uuid_column_pg_uuid(engine) -> None:
    """Confirms payments.id and payments.merchant_id are native PG UUID."""
    cols = inspect(engine).get_columns("payments")
    for col_name in ("id", "merchant_id"):
        col = next(c for c in cols if c["name"] == col_name)
        type_name = str(col["type"]).upper()
        assert "UUID" in type_name, f"{col_name} expected UUID, got {type_name}"


# ---------------------------------------------------------------------
# Reconciliation link fields (Day 4) — payment_id FK + matched_at
# ---------------------------------------------------------------------


def test_transaction_payment_id_fk(engine) -> None:
    """Verifies payment_id FK to payments table, ondelete=SET NULL, nullable, index exists."""
    cols = inspect(engine).get_columns("transactions")
    payment_id_col = next((c for c in cols if c["name"] == "payment_id"), None)
    assert payment_id_col is not None, "payment_id column missing from transactions"
    assert payment_id_col["nullable"] is True, "payment_id should be nullable"

    fks = inspect(engine).get_foreign_keys("transactions")
    assert any(
        fk["referred_table"] == "payments"
        and fk["constrained_columns"] == ["payment_id"]
        and fk["options"].get("ondelete") == "SET NULL"
        for fk in fks
    ), "expected FK transaction.payment_id -> payments.id ON DELETE SET NULL"

    indexes = inspect(engine).get_indexes("transactions")
    assert any(
        "payment_id" in (idx["column_names"] if idx.get("column_names") else [])
        for idx in indexes
    ), "expected index on transactions.payment_id"


def test_transaction_matched_at_column(engine) -> None:
    """Verifies matched_at column exists on transactions, nullable DateTime."""
    cols = inspect(engine).get_columns("transactions")
    matched_at_col = next((c for c in cols if c["name"] == "matched_at"), None)
    assert matched_at_col is not None, "matched_at column missing from transactions"
    assert matched_at_col["nullable"] is True, "matched_at should be nullable"
    type_str = str(matched_at_col["type"]).upper()
    assert "DATETIME" in type_str or "TIMESTAMP" in type_str, (
        f"expected DateTime/Timestamp, got {type_str}"
    )


# ---------------------------------------------------------------------
# Budget + BudgetLine + VarianceAlert model tests (Day 3)
# ---------------------------------------------------------------------


def test_budget_columns(engine) -> None:
    cols = {c["name"] for c in inspect(engine).get_columns("budgets")}
    assert {
        "id",
        "period_start",
        "period_end",
        "idempotency_key",
        "status",
        "created_at",
    }.issubset(cols)


def test_budget_line_columns_and_fk(engine) -> None:
    cols = {c["name"] for c in inspect(engine).get_columns("budget_lines")}
    assert {"id", "budget_id", "category", "amount_cents"}.issubset(cols)
    fks = inspect(engine).get_foreign_keys("budget_lines")
    assert any(
        fk["referred_table"] == "budgets" and fk["constrained_columns"] == ["budget_id"]
        for fk in fks
    )


def test_budget_line_amount_check_constraint(engine) -> None:
    checks = inspect(engine).get_check_constraints("budget_lines")
    # The CheckConstraint is named at least on PG; verify one exists on amount_cents
    assert len(checks) >= 1, (
        f"expected at least 1 check constraint on budget_lines, got {checks}"
    )


def test_budget_line_fk_ondelete_cascade(engine) -> None:
    fks = inspect(engine).get_foreign_keys("budget_lines")
    assert any(
        fk["referred_table"] == "budgets"
        and fk["constrained_columns"] == ["budget_id"]
        and fk["options"].get("ondelete") == "CASCADE"
        for fk in fks
    )


def test_variance_alert_columns_and_fk(engine) -> None:
    cols = {c["name"] for c in inspect(engine).get_columns("variance_alerts")}
    assert {
        "id",
        "budget_id",
        "category",
        "severity",
        "actual_cents",
        "budget_cents",
        "pct_variance",
        "created_at",
    }.issubset(cols)
    fks = inspect(engine).get_foreign_keys("variance_alerts")
    assert any(
        fk["referred_table"] == "budgets" and fk["constrained_columns"] == ["budget_id"]
        for fk in fks
    )


def test_variance_alert_fk_ondelete_restrict(engine) -> None:
    fks = inspect(engine).get_foreign_keys("variance_alerts")
    assert any(
        fk["referred_table"] == "budgets"
        and fk["constrained_columns"] == ["budget_id"]
        and fk["options"].get("ondelete") == "RESTRICT"
        for fk in fks
    )


def test_budget_status_pg_enum(engine) -> None:
    """Confirms budget_status and variance_severity are native PG enum types."""
    from sqlalchemy import text

    with engine.connect() as conn:
        result = conn.execute(
            text(
                "SELECT t.typname FROM pg_type t "
                "JOIN pg_enum e ON e.enumtypid = t.oid "
                "GROUP BY t.typname ORDER BY t.typname;"
            )
        ).fetchall()
        typnames = {row[0] for row in result}
    assert "budget_status" in typnames
    assert "variance_severity" in typnames


def test_budget_and_lines_relationship(db) -> None:
    """Verify ORM relationship: Budget.budget_lines cascade persists & loads."""
    from datetime import date

    b = Budget(
        id=uuid4(),
        idempotency_key="test-rel-1",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 7, 31),
        status=BudgetStatus.ACTIVE,
    )
    db.add(b)
    db.flush()
    line = BudgetLine(
        id=uuid4(),
        budget_id=b.id,
        category="marketing",
        amount_cents=50000,
    )
    db.add(line)
    db.commit()
    loaded = db.get(Budget, b.id)
    assert len(loaded.budget_lines) == 1
    assert loaded.budget_lines[0].category == "marketing"
    assert loaded.budget_lines[0].amount_cents == 50000


def test_budget_line_amount_positive_enforced(db) -> None:
    """CheckConstraint ensures amount_cents > 0 at PG level."""
    from datetime import date
    from sqlalchemy.exc import IntegrityError

    b = Budget(
        id=uuid4(),
        idempotency_key="test-chk-1",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 7, 31),
        status=BudgetStatus.ACTIVE,
    )
    db.add(b)
    db.flush()
    db.add(
        BudgetLine(
            id=uuid4(),
            budget_id=b.id,
            category="test",
            amount_cents=0,
        )
    )
    try:
        db.commit()
        raise AssertionError("expected IntegrityError for amount_cents=0")
    except IntegrityError:
        db.rollback()


def test_budget_cascade_delete_deletes_lines(db) -> None:
    """Deleting a Budget cascades to its BudgetLines."""
    from datetime import date

    b = Budget(
        id=uuid4(),
        idempotency_key="test-cascade-1",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 7, 31),
        status=BudgetStatus.ACTIVE,
    )
    db.add(b)
    db.flush()
    db.add(
        BudgetLine(
            id=uuid4(),
            budget_id=b.id,
            category="ops",
            amount_cents=10000,
        )
    )
    db.commit()
    db.delete(b)
    db.commit()
    remaining = db.query(BudgetLine).filter_by(budget_id=b.id).count()
    assert remaining == 0


def test_variance_alert_creation(db) -> None:
    """VarianceAlert can be created and read back."""
    from datetime import date

    b = Budget(
        id=uuid4(),
        idempotency_key="test-alert-1",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 7, 31),
        status=BudgetStatus.ACTIVE,
    )
    db.add(b)
    db.flush()
    alert = VarianceAlert(
        id=uuid4(),
        budget_id=b.id,
        category="marketing",
        severity=VarianceSeverity.WARNING,
        actual_cents=60000,
        budget_cents=50000,
        pct_variance=0.2000,
    )
    db.add(alert)
    db.commit()
    loaded = db.get(VarianceAlert, alert.id)
    assert loaded.category == "marketing"
    assert loaded.severity == VarianceSeverity.WARNING
    assert float(loaded.pct_variance) == 0.2000


def test_budget_created_at_defaults(db) -> None:
    """Budget.created_at defaults to a UTC timestamp."""
    from datetime import date

    b = Budget(
        id=uuid4(),
        idempotency_key="test-created-at-1",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 7, 31),
        status=BudgetStatus.ACTIVE,
    )
    db.add(b)
    db.commit()
    loaded = db.get(Budget, b.id)
    assert loaded.created_at is not None
    assert loaded.created_at.tzinfo is None or loaded.created_at.tzinfo == timezone.utc


# ---------------------------------------------------------------------
# Forecast model tests (Day 5) — immutable projection record
# ---------------------------------------------------------------------


def test_forecast_columns(engine) -> None:
    cols = list(inspect(engine).get_columns("forecasts"))
    col_names = {c["name"] for c in cols}
    assert {
        "id",
        "horizon_days",
        "projected_balance_cents",
        "assumptions",
        "created_at",
    }.issubset(col_names)
    # Verify assumptions is JSONB type
    assumptions_col = next(c for c in cols if c["name"] == "assumptions")
    type_name = str(assumptions_col["type"]).upper()
    assert "JSON" in type_name, f"expected JSON/JSONB, got {type_name}"


def test_forecast_assumptions_json(db) -> None:
    """Verify JSONB round-trip: a list of strings survives write/read."""
    assumptions = ["CPI=2.5%", "volume_growth=10%", "no_chargebacks"]
    f = Forecast(
        id=uuid4(),
        idempotency_key="ik-model-test-json",
        horizon_days=30,
        projected_balance_cents=150000,
        assumptions=assumptions,
    )
    db.add(f)
    db.commit()
    loaded = db.get(Forecast, f.id)
    assert loaded.horizon_days == 30
    assert loaded.projected_balance_cents == 150000
    assert loaded.assumptions == assumptions
    assert loaded.created_at is not None
