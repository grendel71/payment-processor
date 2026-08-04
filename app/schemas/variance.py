"""Pydantic schemas for variance analysis request/response."""

from uuid import UUID

from pydantic import BaseModel


class VarianceAnalyzeRequest(BaseModel):
    """Request body for POST /variance/analyze."""

    budget_id: UUID


class VarianceAlertItem(BaseModel):
    """Single alert entry in the analyze response."""

    category: str
    severity: str
    hypothesis: str


class VarianceAnalyzeResponse(BaseModel):
    """Response body for POST /variance/analyze."""

    alerts: list[VarianceAlertItem]
