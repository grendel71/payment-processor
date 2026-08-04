"""Pydantic schemas for reconciliation endpoints."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ReconcileMatchRequest(BaseModel):
    """Request body for POST /reconcile/match."""

    transaction_id: UUID
    payment_id: UUID


class ReconcileMatchResponse(BaseModel):
    """Response for a successful reconciliation match."""

    transaction_id: UUID
    payment_id: UUID
    status: str
    matched_at: datetime
