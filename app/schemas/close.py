"""Pydantic schemas for Close Run API routes."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CloseRunCreateRequest(BaseModel):
    """Request payload for POST /close/runs."""
    period: str = Field(..., pattern=r"^\d{4}-\d{2}$", description="YYYY-MM period")


class CloseRunResponse(BaseModel):
    """Response for GET /close/runs/{id} and POST /close/runs."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    period: str
    status: str
    unmatched_count: int
    report_json: dict | None
    created_at: datetime


class CloseRunFinalizedResponse(BaseModel):
    """Response for POST /close/runs/{id}/finalize (includes full report)."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    period: str
    status: str
    unmatched_count: int
    report_json: dict
    created_at: datetime
