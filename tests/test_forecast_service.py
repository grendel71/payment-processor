"""Unit tests for ForecastService: rolling-average projection, history guard,
and Forecast persistence.

Tests call the service directly against the real test Postgres DB with
seeded Transaction fixtures — no mocks. The projection formula is:

  1. Guard: ≥ 30 distinct posted_at dates in transaction history, else
     InsufficientHistoryError (raises for 0 transactions too).
  2. Window: from (most_recent posted_at − 90 days) to most_recent posted_at.
     daily_net_avg = int(sum(all amounts in window) / 90).
  3. current_balance = sum(all transaction amounts, entire history).
  4. projected_balance_cents = current_balance + daily_net_avg × horizon_days.
  5. assumptions = ["90-day rolling average by category"].
"""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.models.account import Account
from app.models.enums import TransactionSource
from app.repositories.transaction import TransactionRepository
from app.services.forecast import ForecastService  # will be created
from app.services.exceptions import InsufficientHistoryError  # will be created

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
TEST_ACCOUNT_ID = UUID("550e8400-e29b-41d4-a716-446655440001")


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


def _create_transaction(
    db,
    amount: int,
    category: str = "payroll",
    posted_at: datetime | None = None,
) -> None:
    """Create a Transaction using TransactionRepository."""
    repo = TransactionRepository(db)
    repo.create(
        id=uuid4(),
        account_id=TEST_ACCOUNT_ID,
        idempotency_key=f"ik-txn-{uuid4().hex[:12]}",
        source=TransactionSource.MANUAL,
        external_id=f"ext-{uuid4().hex[:8]}",
        amount=amount,
        currency="USD",
        category=category,
        description="test transaction",
        posted_at=posted_at or datetime(2026, 7, 15, 12, 0, 0),
    )


# ---------------------------------------------------------------------------
# Fixture: 30 transactions, each -900 cents, one per day (2026-07-01..07-30)
#
# current_balance = -900 × 30 = -27_000
# daily_net_avg   = int(-27_000 / 90) = -300
# horizon = 30 → projected = -27_000 + (-300 × 30) = -27_000 − 9_000 = -36_000
# ---------------------------------------------------------------------------
def _seed_30_day_clean_fixture(db):
    """Seed 30 transactions, one per day, -900 each."""
    _seed_account(db)
    base = datetime(2026, 7, 1, 12, 0, 0)
    for day in range(30):
        _create_transaction(
            db,
            amount=-900,
            category="payroll",
            posted_at=base + timedelta(days=day),
        )


# ---------------------------------------------------------------------------
# Hand-computed projection test
# ---------------------------------------------------------------------------
class TestHandComputedProjection:
    def test_clean_30_day_fixture_projection(self, db):
        """30 transactions of -900 each over 30 days → projection = -36000."""
        _seed_30_day_clean_fixture(db)

        service = ForecastService(db)
        forecast = service.generate_forecast(horizon_days=30)

        assert forecast.horizon_days == 30
        assert forecast.projected_balance_cents == -36_000, (
            f"expected -36000, got {forecast.projected_balance_cents}"
        )
        assert forecast.assumptions == ["90-day rolling average by category"]


# ---------------------------------------------------------------------------
# History guard: exactly 30 distinct days passes
# ---------------------------------------------------------------------------
class TestHistoryGuardBoundary:
    def test_exactly_30_distinct_days_passes(self, db):
        """30 distinct posted_at days is the minimum — should pass without error."""
        _seed_30_day_clean_fixture(db)

        service = ForecastService(db)
        forecast = service.generate_forecast(horizon_days=30)

        assert forecast is not None


# ---------------------------------------------------------------------------
# History guard: 29 days fails
# ---------------------------------------------------------------------------
class TestHistoryGuardInsufficient:
    def test_29_distinct_days_raises_insufficient_history(self, db):
        """29 distinct posted_at days raises InsufficientHistoryError."""
        _seed_account(db)
        base = datetime(2026, 7, 1, 12, 0, 0)
        for day in range(29):  # only 29 days
            _create_transaction(
                db,
                amount=-900,
                category="payroll",
                posted_at=base + timedelta(days=day),
            )

        service = ForecastService(db)
        with pytest.raises(InsufficientHistoryError):
            service.generate_forecast(horizon_days=30)

    def test_zero_transactions_raises_insufficient_history(self, db):
        """Empty transaction history raises InsufficientHistoryError."""
        _seed_account(db)
        # no transactions seeded

        service = ForecastService(db)
        with pytest.raises(InsufficientHistoryError):
            service.generate_forecast(horizon_days=30)


# ---------------------------------------------------------------------------
# Projection with old transactions (outside the 90-day window)
# ---------------------------------------------------------------------------
class TestOldTransactionsOutsideWindow:
    def test_old_transactions_in_current_balance_not_in_window(self, db):
        """Transactions before the 90-day window count toward current_balance
        but NOT the daily net average calculation.

        Fixture:
        - 1 old transaction: 2020-01-01, amount=-90_000 (outside window)
        - 30 window transactions: 2026-07-01..07-30, each -900

        current_balance = -90_000 + (-900 × 30) = -117_000
        daily_net_avg   = int(-27_000 / 90) = -300
        projected       = -117_000 + (-300 × 30) = -126_000
        """
        _seed_account(db)

        # Old transaction, far outside the 90-day window
        _create_transaction(
            db,
            amount=-90_000,
            category="payroll",
            posted_at=datetime(2020, 1, 1, 12, 0, 0),
        )

        # 30 window transactions
        base = datetime(2026, 7, 1, 12, 0, 0)
        for day in range(30):
            _create_transaction(
                db,
                amount=-900,
                category="payroll",
                posted_at=base + timedelta(days=day),
            )

        service = ForecastService(db)
        forecast = service.generate_forecast(horizon_days=30)

        # 30 distinct days from old transaction + 30 window transactions = 31 distinct days
        # But the window calculation only considers trailing 90 days
        expected_projected = -126_000
        assert forecast.projected_balance_cents == expected_projected, (
            f"expected {expected_projected}, got {forecast.projected_balance_cents}"
        )


# ---------------------------------------------------------------------------
# Multi-category fixture
# ---------------------------------------------------------------------------
class TestMultiCategory:
    def test_multi_category_projection(self, db):
        """Multiple categories in the window: each category's net is computed
        independently and summed.

        Fixture (30 distinct days, evenly split):
        - Days 1-15: category "payroll",  each -600 → payroll total = -9_000
        - Days 16-30: category "software", each -300 → software total = -4_500

        current_balance = -9_000 + (-4_500) = -13_500
        daily_net_avg   = int((-9_000 + -4_500) / 90) = int(-13_500 / 90) = -150
        projected       = -13_500 + (-150 × 30) = -13_500 - 4_500 = -18_000
        """
        _seed_account(db)
        base = datetime(2026, 7, 1, 12, 0, 0)

        # Days 1-15: payroll, -600 each
        for day in range(15):
            _create_transaction(
                db,
                amount=-600,
                category="payroll",
                posted_at=base + timedelta(days=day),
            )

        # Days 16-30: software, -300 each
        for day in range(15, 30):
            _create_transaction(
                db,
                amount=-300,
                category="software",
                posted_at=base + timedelta(days=day),
            )

        service = ForecastService(db)
        forecast = service.generate_forecast(horizon_days=30)

        assert forecast.horizon_days == 30
        assert forecast.projected_balance_cents == -18_000, (
            f"expected -18000, got {forecast.projected_balance_cents}"
        )
        assert forecast.assumptions == ["90-day rolling average by category"]


# ---------------------------------------------------------------------------
# Mixed positive and negative amounts (inflows + outflows)
# ---------------------------------------------------------------------------
class TestMixedInflowOutflow:
    def test_inflows_count_in_daily_net(self, db):
        """Inflows (positive amounts) count toward daily net average.

        Inflows are net-positive — they offset outflows in the window sum.

        Fixture: 30 distinct days
        - 15 days of outflow: -600 each = -9_000
        - 15 days of inflow: +600 each = +9_000

        window_sum = -9_000 + 9_000 = 0
        daily_net_avg = int(0 / 90) = 0
        current_balance = 0
        projected = 0 + (0 × 30) = 0
        """
        _seed_account(db)
        base = datetime(2026, 7, 1, 12, 0, 0)

        for day in range(15):
            _create_transaction(
                db,
                amount=-600,
                category="payroll",
                posted_at=base + timedelta(days=day),
            )

        for day in range(15, 30):
            _create_transaction(
                db,
                amount=+600,
                category="deposit",
                posted_at=base + timedelta(days=day),
            )

        service = ForecastService(db)
        forecast = service.generate_forecast(horizon_days=30)

        assert forecast.projected_balance_cents == 0, (
            f"expected 0 (inflow offsets outflow), got {forecast.projected_balance_cents}"
        )


# ---------------------------------------------------------------------------
# Integer division edge case: sum not evenly divisible by 90
# ---------------------------------------------------------------------------
class TestIntegerDivisionEdgeCase:
    def test_non_divisible_window_sum_truncates_toward_zero(self, db):
        """When window_sum is not evenly divisible by 90, int() truncates
        toward zero.

        Fixture: 30 distinct days, each +100 → window_sum = +3000
        daily_net_avg = int(+3000 / 90) = int(33.333...) = 33
        projected = 3000 + (33 × 30) = 3000 + 990 = 3990
        """
        _seed_account(db)
        base = datetime(2026, 7, 1, 12, 0, 0)

        for day in range(30):
            _create_transaction(
                db,
                amount=+100,
                category="deposit",
                posted_at=base + timedelta(days=day),
            )

        service = ForecastService(db)
        forecast = service.generate_forecast(horizon_days=30)

        # int(3000/90) = int(33.333...) = 33
        # projected = 3000 + 33*30 = 3000 + 990 = 3990
        assert forecast.projected_balance_cents == 3990, (
            f"expected 3990, got {forecast.projected_balance_cents}"
        )

    def test_negative_non_divisible_truncates_toward_zero(self, db):
        """When window_sum is negative and not evenly divisible, int() truncates
        toward zero.

        Fixture: 30 distinct days, each -100 → window_sum = -3000
        daily_net_avg = int(-3000 / 90) = int(-33.333...) = -33
        projected = -3000 + (-33 × 30) = -3000 - 990 = -3990
        """
        _seed_account(db)
        base = datetime(2026, 7, 1, 12, 0, 0)

        for day in range(30):
            _create_transaction(
                db,
                amount=-100,
                category="payroll",
                posted_at=base + timedelta(days=day),
            )

        service = ForecastService(db)
        forecast = service.generate_forecast(horizon_days=30)

        # int(-3000/90) = int(-33.333...) = -33
        # projected = -3000 + (-33 * 30) = -3000 - 990 = -3990
        assert forecast.projected_balance_cents == -3990, (
            f"expected -3990, got {forecast.projected_balance_cents}"
        )


# ---------------------------------------------------------------------------
# Assumptions verification
# ---------------------------------------------------------------------------
class TestAssumptions:
    def test_assumptions_stored_correctly(self, db):
        """Forecast.assumptions stores the expected label."""
        _seed_30_day_clean_fixture(db)

        service = ForecastService(db)
        forecast = service.generate_forecast(horizon_days=30)

        assert isinstance(forecast.assumptions, list)
        assert forecast.assumptions == ["90-day rolling average by category"]


# ---------------------------------------------------------------------------
# Window boundaries: transactions exactly at window edges
# ---------------------------------------------------------------------------
class TestWindowBoundaries:
    def test_transaction_at_window_start_included(self, db):
        """Transaction exactly at (reference − 90 days) is included in window.

        Fixture:
        - reference = most recent posted_at = 2026-07-30
        - window_start = reference − 90 days = 2026-05-01
        - txn at 2026-05-01 00:00:00 (exact window start)
        - txn at 2026-07-30 23:59:59 (reference)

        Plus enough other transactions to hit 30 distinct days.

        window_sum = -500 + (28 × -900) + -500 = ...

        Actually let's just test that the boundary transaction is counted.
        We'll use 30 transactions: 1 at window start, 28 in between, 1 at reference.
        All amount=-900 for clean math.
        """
        _seed_account(db)

        # Reference is the most recent transaction (2026-07-30)
        reference = datetime(2026, 7, 30, 23, 59, 59)
        window_start = reference - timedelta(days=90)  # 2026-05-01

        # Transaction at exact window start
        _create_transaction(
            db,
            amount=-900,
            category="payroll",
            posted_at=window_start,
        )

        # 28 middle transactions (2026-05-02 to 2026-07-29)
        for day in range(1, 29):
            _create_transaction(
                db,
                amount=-900,
                category="payroll",
                posted_at=window_start + timedelta(days=day),
            )

        # Transaction at reference (2026-07-30)
        _create_transaction(
            db,
            amount=-900,
            category="payroll",
            posted_at=reference,
        )

        service = ForecastService(db)
        forecast = service.generate_forecast(horizon_days=30)

        # Window has all 30 transactions = -27_000
        # daily_net = int(-27_000 / 90) = -300
        # projected = -27_000 + (-300 × 30) = -36_000
        assert forecast.projected_balance_cents == -36_000, (
            f"expected -36000 (boundary inclusive), got {forecast.projected_balance_cents}"
        )

    def test_transaction_just_before_window_excluded(self, db):
        """Transaction one second before window_start is excluded from window sum
        but included in current_balance.

        Fixture:
        - 1 txn at 2026-04-30 23:59:59 (just before window)
        - 30 txn in window (2026-07-01 to 2026-07-30, -900 each)

        current_balance = old + window = -90_000 + (-27_000) = -117_000
        daily_net_avg = int(-27_000 / 90) = -300  (old txn excluded)
        projected = -117_000 + (-300 × 30) = -126_000
        """
        _seed_account(db)

        # Old transaction just before window
        _create_transaction(
            db,
            amount=-90_000,
            category="payroll",
            posted_at=datetime(2026, 4, 30, 23, 59, 59),
        )

        # 30 window transactions
        base = datetime(2026, 7, 1, 12, 0, 0)
        for day in range(30):
            _create_transaction(
                db,
                amount=-900,
                category="payroll",
                posted_at=base + timedelta(days=day),
            )

        service = ForecastService(db)
        forecast = service.generate_forecast(horizon_days=30)

        expected = -126_000
        assert forecast.projected_balance_cents == expected, (
            f"expected {expected}, got {forecast.projected_balance_cents}"
        )


# ---------------------------------------------------------------------------
# Multiple forecasts can be generated (different horizon_days)
# ---------------------------------------------------------------------------
class TestMultipleForecasts:
    def test_different_horizons_produce_different_projections(self, db):
        """Generating forecasts with different horizon_days yields different
        projected balances."""
        _seed_30_day_clean_fixture(db)

        service = ForecastService(db)
        f30 = service.generate_forecast(horizon_days=30)
        f90 = service.generate_forecast(horizon_days=90)

        # daily_net_avg = -300, current = -27_000
        # f30: -27_000 + (-300 × 30) = -36_000
        # f90: -27_000 + (-300 × 90) = -54_000
        assert f30.projected_balance_cents == -36_000
        assert f90.projected_balance_cents == -54_000
        assert f30.horizon_days == 30
        assert f90.horizon_days == 90
        # Each is a separate persisted row
        assert f30.id != f90.id
