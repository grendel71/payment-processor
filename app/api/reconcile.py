"""Reconciliation API routes.

Routes stay thin: parse request, call ReconcileService, commit, serialize.
All domain rules live in the service layer.
"""
from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import DbDep, IdempotencyKeyDep
from app.schemas.reconcile import ReconcileMatchRequest, ReconcileMatchResponse
from app.schemas.transaction import TransactionResponse
from app.services.reconcile import ReconcileService

router = APIRouter(prefix="/reconcile", tags=["reconcile"])


@router.post("/match", response_model=ReconcileMatchResponse)
def match_transaction(
    payload: ReconcileMatchRequest,
    db: Session = DbDep,
    idempotency_key: str = IdempotencyKeyDep,
) -> ReconcileMatchResponse:
    svc = ReconcileService(db)
    txn = svc.match_transaction(
        transaction_id=payload.transaction_id,
        payment_id=payload.payment_id,
    )
    db.commit()
    return ReconcileMatchResponse(
        transaction_id=txn.id,
        payment_id=txn.payment_id,
        status=txn.status.value,
        matched_at=txn.matched_at,
    )


@router.get("/unmatched", response_model=list[TransactionResponse])
def list_unmatched(
    period: str = Query(..., pattern=r"^\d{4}-\d{2}$", description="YYYY-MM period"),
    db: Session = DbDep,
) -> list[TransactionResponse]:
    """List pending/unmatched transactions for a given YYYY-MM period."""
    year, month = period.split("-")
    year_int, month_int = int(year), int(month)
    period_start = date(year_int, month_int, 1)
    # Last day of month
    if month_int == 12:
        period_end = date(year_int, 12, 31)
    else:
        period_end = date(year_int, month_int + 1, 1).replace(day=1)
        from datetime import timedelta
        period_end = period_end - timedelta(days=1)

    svc = ReconcileService(db)
    txns = svc.get_unmatched(period_start, period_end)
    return [TransactionResponse.model_validate(t) for t in txns]
