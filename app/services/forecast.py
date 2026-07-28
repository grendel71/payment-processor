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

Two public methods:
  - ``generate_forecast(horizon_days[, idempotency_key])`` — internal /
    programmatic use (returns Forecast, no audit event).
  - ``create_forecast(idempotency_key, horizon_days)`` — API-facing
    (idempotency check + generate + audit event, returns (Forecast, bool)).
"""
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.forecast import Forecast
from app.models.transaction import Transaction
from app.repositories.audit_event import AuditEventRepository
from app.repositories.forecast import ForecastRepository
from app.services.exceptions import (
    IdempotencyConflictError,
    InsufficientHistoryError,
)


class ForecastService:
    """Generate a point-in-time cash flow forecast from historical transaction data.

    Usage::

        service = ForecastService(session)
        forecast, newly_created = service.create_forecast("ik-123", horizon_days=90)
        session.commit()  # caller commits, service does not
    """

    ASSUMPTIONS = ["90-day rolling average by category"]
    WINDOW_DAYS = 90
    MIN_DISTINCT_DAYS = 30

    def __init__(self, session: Session) -> None:
        self._session = session
        self._forecasts = ForecastRepository(session)
        self._audit = AuditEventRepository(session)

    # ------------------------------------------------------------------
    # Core projection (internal / programmatic use, no idempotency check)
    # ------------------------------------------------------------------
    def generate_forecast(
        self, horizon_days: int, *, idempotency_key: str | None = None,
    ) -> Forecast:
        """Generate a rolling-average forecast and persist it.

        Returns the persisted (flushed, not committed) Forecast ORM instance.

        ``idempotency_key`` is optional — when not provided, an automatic
        key is generated. Use ``create_forecast`` for the full
        idempotency-checked API workflow.

        Raises:
            InsufficientHistoryError: if fewer than 30 distinct posted_at
                dates exist in the transaction history (including 0).
        """
        # 1. Guard: count distinct posted_at dates
        distinct_days: int = (
            self._session.query(
                func.count(func.distinct(func.date(Transaction.posted_at)))
            )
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
        if most_recent is None:  # safety check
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
        key = idempotency_key or f"auto-{uuid4().hex}"
        return self._forecasts.create(
            idempotency_key=key,
            horizon_days=horizon_days,
            projected_balance_cents=projected_balance_cents,
            assumptions=self.ASSUMPTIONS,
        )

    # ------------------------------------------------------------------
    # API-facing (idempotency check + audit event)
    # ------------------------------------------------------------------
    def create_forecast(
        self, idempotency_key: str, horizon_days: int,
    ) -> tuple[Forecast, bool]:
        """Create or replay a forecast with idempotency guard and audit.

        Returns ``(forecast, newly_created)``. On replay (same
        idempotency key and same horizon_days), returns the existing
        forecast with ``newly_created=False``.

        Raises:
            IdempotencyConflictError: if the idempotency key exists but
                with a different horizon_days.
            InsufficientHistoryError: if fewer than 30 distinct posted_at
                dates exist.
        """
        # Idempotency: check for existing
        existing = self._forecasts.get_by_idempotency(idempotency_key)
        if existing is not None:
            if existing.horizon_days == horizon_days:
                return existing, False
            raise IdempotencyConflictError(idempotency_key)

        # Generate and persist
        forecast = self.generate_forecast(
            horizon_days=horizon_days, idempotency_key=idempotency_key,
        )

        # Audit
        self._audit.create_generic(
            entity_type="forecast",
            entity_id=forecast.id,
            event_type="forecast_created",
            payload={
                "horizon_days": horizon_days,
                "projected_balance_cents": forecast.projected_balance_cents,
            },
        )

        return forecast, True

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------
    def get_forecast(self, forecast_id: str) -> Forecast:
        """Get forecast by ID, raising ForecastNotFoundError if missing."""
        from uuid import UUID

        from app.services.exceptions import ForecastNotFoundError

        forecast = self._forecasts.get_by_id(UUID(forecast_id))
        if forecast is None:
            raise ForecastNotFoundError(UUID(forecast_id))
        return forecast
