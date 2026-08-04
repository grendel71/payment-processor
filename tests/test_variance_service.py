"""Unit tests for VarianceService: threshold flagging, severity calculation,
and VarianceAlert persistence.

Tests call the service directly against the real test Postgres DB with
actual Transaction/Budget/BudgetLine fixtures -- no mocks.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.models.account import Account
from app.models.enums import TransactionSource, VarianceSeverity
from app.repositories.budget import BudgetRepository
from app.repositories.transaction import TransactionRepository
from app.services.exceptions import BudgetHasNoLinesError, BudgetNotFoundError
from app.services.variance import VarianceService

# ---------------------------------------------------------------------------
# Test constants -- budget_cents=100_000 ($1,000.00) gives clean percentages
# ---------------------------------------------------------------------------
BUDGET_CENTS = 100_000  # $1,000.00
TEST_ACCOUNT_ID = UUID("550e8400-e29b-41d4-a716-446655440001")
PERIOD_START = date(2026, 7, 1)
PERIOD_END = date(2026, 9, 30)

# For posted_at: budget period dates are date, Transactions have datetime
PERIOD_START_DT = datetime(2026, 7, 1, 12, 0, 0)
PERIOD_END_DT = datetime(2026, 9, 30, 12, 0, 0)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _seed_account(db):
    """Ensure the test account exists (FK required by Transaction)."""
    existing = db.get(Account, TEST_ACCOUNT_ID)
    if existing is not None:
        return existing
    account = Account(id=TEST_ACCOUNT_ID, name="Test Account", type="checking")
    db.add(account)
    db.flush()
    return account


def _create_budget(
    db,
    period_start=PERIOD_START,
    period_end=PERIOD_END,
    lines=None,
):
    """Create a Budget with BudgetLines using BudgetRepository."""
    if lines is None:
        lines = [{"category": "payroll", "amount_cents": BUDGET_CENTS}]
    repo = BudgetRepository(db)
    return repo.create(
        id=uuid4(),
        idempotency_key=f"ik-bud-{uuid4().hex[:8]}",
        period_start=period_start,
        period_end=period_end,
        lines=lines,
    )


def _create_transaction(
    db,
    amount,
    category,
    posted_at=PERIOD_START_DT,
):
    """Create a Transaction using TransactionRepository."""
    repo = TransactionRepository(db)
    return repo.create(
        id=uuid4(),
        account_id=TEST_ACCOUNT_ID,
        idempotency_key=f"ik-txn-{uuid4().hex[:12]}",
        source=TransactionSource.MANUAL,
        external_id=f"ext-{uuid4().hex[:8]}",
        amount=amount,
        currency="USD",
        category=category,
        description="test transaction",
        posted_at=posted_at,
    )


def _run_calculate(db, budget_id):
    """Run VarianceService.calculate_variance and return results."""
    service = VarianceService(db)
    return service.calculate_variance(budget_id)


# ---------------------------------------------------------------------------
# Test: budget not found
# ---------------------------------------------------------------------------
class TestBudgetNotFound:
    def test_calculate_variance_raises_for_nonexistent_budget(self, db):
        """Service raises BudgetNotFoundError when budget does not exist."""
        service = VarianceService(db)
        fake_id = uuid4()
        with pytest.raises(BudgetNotFoundError) as exc_info:
            service.calculate_variance(fake_id)
        assert exc_info.value.budget_id == fake_id


# ---------------------------------------------------------------------------
# Test: budget with no lines (defense-in-depth)
# ---------------------------------------------------------------------------
class TestBudgetNoLines:
    def test_raises_BudgetHasNoLinesError_when_budget_has_no_lines(self, db):
        """Budget with zero budget_lines raises BudgetHasNoLinesError.

        This is defense-in-depth: the API layer (Task 2) already enforces
        non-empty lines at 422, but this service check guards against
        direct calls with an empty-line budget.
        """
        _seed_account(db)
        # Create budget with empty lines list -- use repo directly
        # to bypass the API's non-empty-lines validation
        budget = _create_budget(
            db, lines=[{"category": "payroll", "amount_cents": BUDGET_CENTS}]
        )
        # Now remove the line to simulate a direct-DB edge case
        db.delete(budget.budget_lines[0])
        db.flush()
        # Re-fetch so model relationships reflect the deletion
        db.expire_all()

        with pytest.raises(BudgetHasNoLinesError) as exc_info:
            _run_calculate(db, budget.id)
        assert exc_info.value.budget_id == budget.id


# ---------------------------------------------------------------------------
# Test: exact match (0% variance) -- should not be flagged
# ---------------------------------------------------------------------------
class TestExactMatch:
    def test_exact_match_not_flagged(self, db):
        """When actual == budget (0% variance), category is not flagged."""
        _seed_account(db)
        budget = _create_budget(db)
        _create_transaction(db, amount=-BUDGET_CENTS, category="payroll")

        results = _run_calculate(db, budget.id)
        assert len(results) == 1
        r = results[0]
        assert r.category == "payroll"
        assert r.actual_cents == BUDGET_CENTS
        assert r.budget_cents == BUDGET_CENTS
        assert r.pct_variance == 0
        assert r.flagged is False
        assert r.severity is None


# ---------------------------------------------------------------------------
# Test: 9.9% variance -- NOT flagged (must be > 0.10)
# ---------------------------------------------------------------------------
class TestVarianceThreshold:
    def test_99pct_not_flagged(self, db):
        """9.9% variance is <= 0.10 threshold, so NOT flagged."""
        _seed_account(db)
        budget = _create_budget(db)
        # actual = 109900, budget = 100000 => 9900/100000 = 0.099 = 9.9%
        _create_transaction(db, amount=-109_900, category="payroll")

        results = _run_calculate(db, budget.id)
        assert len(results) == 1
        r = results[0]
        assert r.actual_cents == 109_900
        assert r.pct_variance == Decimal("0.099")
        assert r.flagged is False
        assert r.severity is None

    def test_100pct_not_flagged(self, db):
        """10.0% exactly is NOT > 0.10, so NOT flagged (boundary)."""
        _seed_account(db)
        budget = _create_budget(db)
        _create_transaction(db, amount=-110_000, category="payroll")

        results = _run_calculate(db, budget.id)
        assert len(results) == 1
        r = results[0]
        assert r.actual_cents == 110_000
        assert r.pct_variance == Decimal("0.100")
        assert r.flagged is False
        assert r.severity is None

    def test_101pct_flagged_info(self, db):
        """10.1% variance IS > 0.10, so flagged as info (10.1% < 15%)."""
        _seed_account(db)
        budget = _create_budget(db)
        _create_transaction(db, amount=-110_100, category="payroll")

        results = _run_calculate(db, budget.id)
        assert len(results) == 1
        r = results[0]
        assert r.actual_cents == 110_100
        assert r.pct_variance == Decimal("0.101")
        assert r.flagged is True
        assert r.severity == VarianceSeverity.INFO


# ---------------------------------------------------------------------------
# Test: severity boundaries (15% and 25%)
# ---------------------------------------------------------------------------
class TestSeverityBoundaries:
    def test_15pct_exactly_is_warning(self, db):
        """At exactly 15% variance, severity is WARNING (not info).

        pct_variance=0.15:  0.15 >= 0.15  =>  NOT info (< 0.15).
                            0.15 <= 0.25  =>  warning.
        """
        _seed_account(db)
        budget = _create_budget(db)
        _create_transaction(db, amount=-115_000, category="payroll")

        results = _run_calculate(db, budget.id)
        r = results[0]
        assert r.actual_cents == 115_000
        assert r.pct_variance == Decimal("0.150")
        assert r.flagged is True
        assert r.severity == VarianceSeverity.WARNING, (
            f"expected WARNING at exactly 15%, got {r.severity}"
        )

    def test_149pct_is_info(self, db):
        """At 14.9% variance, severity is INFO (< 15%)."""
        _seed_account(db)
        budget = _create_budget(db)
        _create_transaction(db, amount=-114_900, category="payroll")

        results = _run_calculate(db, budget.id)
        r = results[0]
        assert r.actual_cents == 114_900
        assert r.pct_variance == Decimal("0.149")
        assert r.flagged is True
        assert r.severity == VarianceSeverity.INFO

    def test_25pct_exactly_is_warning(self, db):
        """At exactly 25% variance, severity is WARNING (not critical).

        pct_variance=0.25:  0.25 <= 0.25  =>  warning.
        """
        _seed_account(db)
        budget = _create_budget(db)
        _create_transaction(db, amount=-125_000, category="payroll")

        results = _run_calculate(db, budget.id)
        r = results[0]
        assert r.actual_cents == 125_000
        assert r.pct_variance == Decimal("0.250")
        assert r.flagged is True
        assert r.severity == VarianceSeverity.WARNING, (
            f"expected WARNING at exactly 25%, got {r.severity}"
        )

    def test_251pct_is_critical(self, db):
        """At 25.1% variance, severity is CRITICAL (> 25%)."""
        _seed_account(db)
        budget = _create_budget(db)
        _create_transaction(db, amount=-125_100, category="payroll")

        results = _run_calculate(db, budget.id)
        r = results[0]
        assert r.actual_cents == 125_100
        assert r.pct_variance == Decimal("0.251")
        assert r.flagged is True
        assert r.severity == VarianceSeverity.CRITICAL


# ---------------------------------------------------------------------------
# Test: no transactions in a budgeted category (100% variance -> critical)
# ---------------------------------------------------------------------------
class TestNoActualSpend:
    def test_no_transactions_in_budgeted_category_flagged_critical(self, db):
        """Category with budget line but zero actual spend: 100% variance, critical.

        |0 - budget| / budget = 1.0 > 0.25 => CRITICAL.
        """
        _seed_account(db)
        budget = _create_budget(db)
        # No transactions created for "payroll"

        results = _run_calculate(db, budget.id)
        r = results[0]
        assert r.actual_cents == 0
        assert r.budget_cents == BUDGET_CENTS
        assert r.pct_variance == 1
        assert r.flagged is True
        assert r.severity == VarianceSeverity.CRITICAL


# ---------------------------------------------------------------------------
# Test: category not in budget (unbudgeted category) -> skipped
# ---------------------------------------------------------------------------
class TestUnbudgetedCategory:
    def test_category_not_in_budget_is_skipped(self, db):
        """Transactions in a category with NO BudgetLine are skipped entirely.

        The budget has only a "payroll" line. A "software" transaction
        should NOT appear in results (no division by zero, and unbudgeted
        spend isn't a budget variance).
        """
        _seed_account(db)
        budget = _create_budget(
            db, lines=[{"category": "payroll", "amount_cents": BUDGET_CENTS}]
        )
        # Transaction in unbudgeted category
        _create_transaction(db, amount=-50_000, category="software")

        results = _run_calculate(db, budget.id)
        assert len(results) == 1
        assert results[0].category == "payroll"
        # Software is not in results


# ---------------------------------------------------------------------------
# Test: inflow transactions (positive amounts) ignored
# ---------------------------------------------------------------------------
class TestInflowIgnored:
    def test_positive_amount_transactions_not_counted(self, db):
        """Only outflows (amount < 0) count toward actual spend.

        A positive transaction (inflow, e.g. refund) in the same category
        should be ignored when computing actuals.
        """
        _seed_account(db)
        budget = _create_budget(db)
        _create_transaction(db, amount=-80_000, category="payroll")  # outflow
        _create_transaction(db, amount=+20_000, category="payroll")  # inflow, ignored

        results = _run_calculate(db, budget.id)
        r = results[0]
        assert r.actual_cents == 80_000, (
            f"expected 80000 (only outflow), got {r.actual_cents}"
        )


# ---------------------------------------------------------------------------
# Test: multiple categories, mixed flagging
# ---------------------------------------------------------------------------
class TestMultipleCategories:
    def test_mixed_categories_correct_flagging(self, db):
        """Multiple categories: each independently evaluated for variance."""
        _seed_account(db)
        budget = _create_budget(
            db,
            lines=[
                {"category": "payroll", "amount_cents": BUDGET_CENTS},
                {"category": "software", "amount_cents": BUDGET_CENTS},
                {"category": "marketing", "amount_cents": BUDGET_CENTS},
            ],
        )
        # payroll: exact match (not flagged)
        _create_transaction(db, amount=-100_000, category="payroll")
        # software: 20% over => flagged warning
        _create_transaction(db, amount=-120_000, category="software")
        # marketing: no transactions => flagged critical (100%)
        # (no transaction for marketing)

        results = _run_calculate(db, budget.id)
        assert len(results) == 3

        by_cat = {r.category: r for r in results}

        assert by_cat["payroll"].flagged is False
        assert by_cat["payroll"].actual_cents == 100_000

        assert by_cat["software"].flagged is True
        assert by_cat["software"].severity == VarianceSeverity.WARNING
        assert by_cat["software"].actual_cents == 120_000

        assert by_cat["marketing"].flagged is True
        assert by_cat["marketing"].severity == VarianceSeverity.CRITICAL
        assert by_cat["marketing"].actual_cents == 0


# ---------------------------------------------------------------------------
# Test: VarianceAlert persistence for flagged categories
# ---------------------------------------------------------------------------
class TestAlertPersistence:
    def test_alerts_persisted_for_flagged_only(self, db):
        """VarianceAlert rows are flushed for each flagged category, not unflagged."""
        _seed_account(db)
        budget = _create_budget(
            db,
            lines=[
                {"category": "payroll", "amount_cents": BUDGET_CENTS},  # will match
                {"category": "software", "amount_cents": BUDGET_CENTS},  # will flag
            ],
        )
        _create_transaction(db, amount=-100_000, category="payroll")  # exact match
        _create_transaction(db, amount=-130_000, category="software")  # 30% -> critical

        _run_calculate(db, budget.id)

        # Verify alerts were flushed to the session
        from app.models.variance_alert import VarianceAlert

        alerts = (
            db.query(VarianceAlert).filter(VarianceAlert.budget_id == budget.id).all()
        )

        alert_categories = {a.category for a in alerts}
        assert alert_categories == {"software"}, (
            f"expected alert only for 'software', got {alert_categories}"
        )
        software_alert = alerts[0]
        assert software_alert.severity == VarianceSeverity.CRITICAL
        assert software_alert.actual_cents == 130_000
        assert software_alert.budget_cents == BUDGET_CENTS

    def test_no_alerts_persisted_when_nothing_flagged(self, db):
        """When no categories are flagged, no VarianceAlert rows are created."""
        _seed_account(db)
        budget = _create_budget(db)
        _create_transaction(db, amount=-100_000, category="payroll")  # exact match

        _run_calculate(db, budget.id)

        from app.models.variance_alert import VarianceAlert

        count = (
            db.query(VarianceAlert).filter(VarianceAlert.budget_id == budget.id).count()
        )
        assert count == 0


# ---------------------------------------------------------------------------
# Test: transactions outside the budget period are ignored
# ---------------------------------------------------------------------------
class TestPeriodFiltering:
    def test_transactions_outside_period_ignored(self, db):
        """Transactions with posted_at outside [period_start, period_end] are ignored."""
        _seed_account(db)
        budget = _create_budget(db)
        # Inside period
        _create_transaction(
            db,
            amount=-80_000,
            category="payroll",
            posted_at=datetime(2026, 7, 15, 12, 0, 0),
        )
        # Outside period (before)
        _create_transaction(
            db,
            amount=-50_000,
            category="payroll",
            posted_at=datetime(2026, 6, 30, 23, 59, 59),
        )
        # Outside period (after)
        _create_transaction(
            db,
            amount=-30_000,
            category="payroll",
            posted_at=datetime(2026, 10, 1, 0, 0, 0),
        )

        results = _run_calculate(db, budget.id)
        r = results[0]
        assert r.actual_cents == 80_000, (
            f"expected 80000 (only in-period), got {r.actual_cents}"
        )

    def test_transactions_at_period_boundaries_included(self, db):
        """Transactions exactly at period_start or period_end are INCLUDED (inclusive range)."""
        _seed_account(db)
        budget = _create_budget(db)
        _create_transaction(
            db,
            amount=-30_000,
            category="payroll",
            posted_at=datetime(2026, 7, 1, 0, 0, 0),  # period_start
        )
        _create_transaction(
            db,
            amount=-50_000,
            category="payroll",
            posted_at=datetime(2026, 9, 30, 23, 59, 59),  # period_end
        )

        results = _run_calculate(db, budget.id)
        r = results[0]
        assert r.actual_cents == 80_000, (
            f"expected 80000 (boundary inclusive), got {r.actual_cents}"
        )
