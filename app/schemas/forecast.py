"""Pydantic schemas for forecast request/response."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ForecastCreate(BaseModel):
    horizon_days: int = Field(..., ge=1, le=365)


class ForecastResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    horizon_days: int
    projected_balance_cents: int
    assumptions: list[str]
    created_at: datetime
