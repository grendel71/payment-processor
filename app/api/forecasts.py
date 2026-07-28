"""Forecast API routes.

Routes stay thin: parse request, call ForecastService, commit, serialize.
All domain rules live in the service layer.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import DbDep, IdempotencyKeyDep
from app.schemas.forecast import ForecastCreate, ForecastResponse
from app.services.forecast import ForecastService

router = APIRouter(prefix="/forecasts", tags=["forecasts"])


@router.post(
    "", response_model=ForecastResponse, status_code=status.HTTP_201_CREATED,
)
def create_forecast(
    payload: ForecastCreate,
    response: Response,
    db: Session = DbDep,
    idempotency_key: str = IdempotencyKeyDep,
) -> ForecastResponse:
    svc = ForecastService(db)
    forecast, newly_created = svc.create_forecast(
        idempotency_key=idempotency_key,
        horizon_days=payload.horizon_days,
    )
    db.commit()
    response.status_code = (
        status.HTTP_201_CREATED if newly_created else status.HTTP_200_OK
    )
    # Re-fetch to get a fresh, session-bound instance after commit
    fresh = svc.get_forecast(str(forecast.id))
    return ForecastResponse.model_validate(fresh)


@router.get("/{forecast_id}", response_model=ForecastResponse)
def get_forecast(forecast_id: UUID, db: Session = DbDep) -> ForecastResponse:
    forecast = ForecastService(db).get_forecast(str(forecast_id))
    return ForecastResponse.model_validate(forecast)
