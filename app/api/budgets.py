"""Budget API routes.

Routes stay thin: parse request, call BudgetService, commit, serialize.
All domain rules live in the service layer.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import DbDep, IdempotencyKeyDep
from app.schemas.budget import BudgetCreate, BudgetResponse
from app.services.budget import BudgetService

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
