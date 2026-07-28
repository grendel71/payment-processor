"""Forecast repository: thin create/get_by_id access.

Forecasts are immutable once written — no update or delete path.
"""
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.models.forecast import Forecast


class ForecastRepository:
    """Thin repository for Forecast persistence.

    Follows the same pattern as other repos: adds the ORM object to the
    session and flushes. Does NOT commit — the caller owns the
    transaction boundary.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        horizon_days: int,
        projected_balance_cents: int,
        assumptions: list[str],
    ) -> Forecast:
        forecast = Forecast(
            id=uuid4(),
            horizon_days=horizon_days,
            projected_balance_cents=projected_balance_cents,
            assumptions=assumptions,
        )
        self._session.add(forecast)
        self._session.flush()
        return forecast

    def get_by_id(self, forecast_id: UUID) -> Forecast | None:
        return self._session.get(Forecast, forecast_id)
