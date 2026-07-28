"""Forecast service: rolling-average cash flow projection.

Formula (deterministic, unit-testable):
  1. Require ≥ 30 distinct posted_at dates in transaction history, else
     InsufficientHistoryError (includes the 0-transaction case).
  2. Reference point: most recent posted_at across all transactions.
  3. Trailing 90-day window: [reference − 90 days, reference].
  4. daily_net_avg = int(sum of all amounts in window / 90).
  5. current_balance = sum of ALL transaction amounts (entire history).
  6. projected_balance_cents = current_balance + daily_net_avg × horizon_days.
  7. assumptions = ["90-day rolling average by category"].

The service does NOT commit. The caller (API route) owns the transaction
boundary and calls session.commit().
"""
from datetime import timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.forecast import Forecast
from app.models.transaction import Transaction
from app.repositories.forecast import ForecastRepository
from app.services.exceptions import InsufficientHistoryError


class ForecastService:
    """Generate a point-in-time cash flow forecast from historical transaction data.

    Usage::

        service = ForecastService(session)
        forecast = service.generate_forecast(horizon_days=30)
        session.commit()  # caller commits, service does not
    """

    ASSUMPTIONS = ["90-day rolling average by category"]
    WINDOW_DAYS = 90
    MIN_DISTINCT_DAYS = 30

    def __init__(self, session: Session) -> None:
        self._session = session
        self._forecasts = ForecastRepository(session)

    def generate_forecast(self, horizon_days: int) -> Forecast:
        """Generate a rolling-average forecast.

        Raises:
            InsufficientHistoryError: if fewer than 30 distinct posted_at
                dates exist in the transaction history (including 0).
        """
        # 1. Guard: count distinct posted_at dates
        distinct_days: int = (
            self._session.query(func.count(func.distinct(func.date(Transaction.posted_at))))
            .scalar()
        )
        if distinct_days < self.MIN_DISTINCT_DAYS:
            raise InsufficientHistoryError(distinct_days)

        # 2. Reference point: most recent posted_at
        most_recent: Transaction | None = (
            self._session.query(Transaction)
            .order_by(Transaction.posted_at.desc())
            .first()
        )
        # distinct_days ≥ 30 already guarantees at least one transaction,
        # but keep this as a safety check
        if most_recent is None:
            raise InsufficientHistoryError(0)

        reference = most_recent.posted_at
        window_start = reference - timedelta(days=self.WINDOW_DAYS)

        # 3. Sum of all amounts in the trailing window
        window_sum: int = (
            self._session.query(func.coalesce(func.sum(Transaction.amount), 0))
            .filter(
                Transaction.posted_at >= window_start,
                Transaction.posted_at <= reference,
            )
            .scalar()
        )

        # 4. Current balance = sum of ALL transaction amounts
        current_balance: int = (
            self._session.query(func.coalesce(func.sum(Transaction.amount), 0))
            .scalar()
        )

        # 5. Compute daily net average and projection
        daily_net_avg: int = int(window_sum / self.WINDOW_DAYS)
        projected_balance_cents: int = current_balance + daily_net_avg * horizon_days

        # 6. Persist (flush, don't commit)
        return self._forecasts.create(
            horizon_days=horizon_days,
            projected_balance_cents=projected_balance_cents,
            assumptions=self.ASSUMPTIONS,
        )
