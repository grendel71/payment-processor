"""Pydantic schemas for budget request/response."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

from app.models.enums import VarianceSeverity


def _amount_positive(v: int) -> int:
    if v <= 0:
        raise ValueError("amount_cents must be positive")
    return v


class BudgetLineCreate(BaseModel):
    category: str = Field(min_length=1, max_length=64)
    amount_cents: Annotated[int, AfterValidator(_amount_positive)] = Field(
        ..., description="Budgeted amount in integer cents (must be > 0)"
    )


class BudgetCreate(BaseModel):
    period_start: date
    period_end: date
    lines: list[BudgetLineCreate]

    @model_validator(mode="after")
    def _lines_non_empty(self) -> "BudgetCreate":
        if len(self.lines) == 0:
            raise ValueError("lines must contain at least one budget line")
        return self

    @model_validator(mode="after")
    def _no_duplicate_categories(self) -> "BudgetCreate":
        categories = [line.category for line in self.lines]
        if len(categories) != len(set(categories)):
            raise ValueError("budget lines must have unique categories")
        return self


class BudgetLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    category: str
    amount_cents: int


class BudgetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    period_start: date
    period_end: date
    status: str
    created_at: datetime
    lines: list[BudgetLineResponse] = Field(validation_alias="budget_lines")


class VarianceCategoryResponse(BaseModel):
    """Single category's budget-vs-actual variance.

    Intentionally omits ``from_attributes`` — constructed explicitly from
    ``VarianceResult`` dataclass fields, not via ORM ``model_validate``.
    """

    category: str
    budget_cents: int
    actual_cents: int
    pct_variance: float
    severity: VarianceSeverity | None = None
    flagged: bool


class VarianceReportResponse(BaseModel):
    """Full variance report for a budget."""

    budget_id: UUID
    categories: list[VarianceCategoryResponse]
