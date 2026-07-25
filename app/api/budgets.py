"""Budget API routes.

Routes stay thin: parse request, call BudgetService, commit, serialize.
All domain rules live in the service layer.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import DbDep, IdempotencyKeyDep
from app.schemas.budget import (
    BudgetCreate,
    BudgetResponse,
    VarianceCategoryResponse,
    VarianceReportResponse,
)
from app.services.budget import BudgetService
from app.services.variance import VarianceService

router = APIRouter(prefix="/budgets", tags=["budgets"])


@router.post("", response_model=BudgetResponse, status_code=status.HTTP_201_CREATED)
def create_budget(
    payload: BudgetCreate,
    response: Response,
    db: Session = DbDep,
    idempotency_key: str = IdempotencyKeyDep,
) -> BudgetResponse:
    svc = BudgetService(db)
    budget, newly_created = svc.create_budget(
        idempotency_key=idempotency_key,
        period_start=payload.period_start,
        period_end=payload.period_end,
        lines=[line.model_dump() for line in payload.lines],
    )
    db.commit()
    response.status_code = (
        status.HTTP_201_CREATED if newly_created else status.HTTP_200_OK
    )
    fresh = svc.get_budget(budget.id)
    return BudgetResponse.model_validate(fresh)


@router.get("/{budget_id}", response_model=BudgetResponse)
def get_budget(budget_id: UUID, db: Session = DbDep) -> BudgetResponse:
    budget = BudgetService(db).get_budget(budget_id)
    return BudgetResponse.model_validate(budget)


@router.get("/{budget_id}/variance", response_model=VarianceReportResponse)
def get_budget_variance(
    budget_id: UUID,
    db: Session = DbDep,
) -> VarianceReportResponse:
    """Compute budget-vs-actual variance for each category.

    NOTE: while GET, this endpoint writes VarianceAlert rows as a side
    effect (each flagged category gets a persisted alert).  This is a
    pragmatic tradeoff: the side effect doesn't affect the response data
    and is idempotent per calculation, making the endpoint functionally
    read-only from the consumer's perspective.
    """
    results = VarianceService(db).calculate_variance(budget_id)
    db.commit()
    return VarianceReportResponse(
        budget_id=budget_id,
        categories=[
            VarianceCategoryResponse(
                category=r.category,
                budget_cents=r.budget_cents,
                actual_cents=r.actual_cents,
                pct_variance=float(r.pct_variance),  # safe: percentage display
                # value, not a currency amount; full Decimal precision retained
                # in the persisted VarianceAlert row
                severity=r.severity,
                flagged=r.flagged,
            )
            for r in results
        ],
    )
