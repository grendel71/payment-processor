"""Pydantic schemas for transaction request/response."""
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class TransactionCreate(BaseModel):
    source: str = Field(default="manual")
    external_id: str = Field(min_length=1, max_length=255)
    account_id: UUID
    amount: int = Field(..., description="Amount in integer cents (negative = outflow)")
    currency: str = Field(default="USD", min_length=3, max_length=3)
    category: str = Field(min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=512)
    posted_at: datetime


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    source: str
    amount: int
    category: str
    status: str
    created_at: datetime


class SyncResponse(BaseModel):
    synced_count: int
    skipped_duplicates: int
    last_sync_at: datetime
