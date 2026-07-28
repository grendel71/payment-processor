"""Close Run API routes.

Routes stay thin: parse request, call CloseRunService, commit, serialize.
All domain rules live in the service layer.
"""
from calendar import monthrange
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import DbDep, IdempotencyKeyDep
from app.models.enums import CloseRunStatus
from app.repositories.audit_event import AuditEventRepository
from app.repositories.close_run import CloseRunRepository
from app.repositories.transaction import TransactionRepository
from app.schemas.close import (
    CloseRunCreateRequest,
    CloseRunFinalizedResponse,
    CloseRunResponse,
)
from app.services.close_run import CloseRunService
from app.services.reconcile import ReconcileService

router = APIRouter(prefix="/close/runs", tags=["close"])


def _parse_period(period: str) -> tuple[date, date]:
    """Parse YYYY-MM period string to (period_start, period_end) dates.
    
    Raises HTTPException 400 if invalid format or month out of range.
    """
    if len(period) != 7 or period[4] != "-":
        raise HTTPException(
            status_code=400,
            detail=f"Invalid period format: {period!r}. Expected YYYY-MM.",
        )
    
    try:
        year, month = period.split("-")
        year_int, month_int = int(year), int(month)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid period format: {period!r}. Expected YYYY-MM with numeric values.",
        )
    
    if not (1 <= month_int <= 12):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid month: {month_int}. Must be 1-12.",
        )
    
    period_start = date(year_int, month_int, 1)
    last_day = monthrange(year_int, month_int)[1]
    period_end = date(year_int, month_int, last_day)
    
    return period_start, period_end


@router.post("", response_model=CloseRunResponse, status_code=status.HTTP_201_CREATED)
def create_close_run(
    payload: CloseRunCreateRequest,
    db: Session = DbDep,
    idempotency_key: str = IdempotencyKeyDep,
) -> CloseRunResponse:
    """Create a new close run for a period.
    
    Computes unmatched transaction count and auto-advances:
    - OPEN → RECONCILING (always)
    - RECONCILING → REVIEWING (if unmatched_count <= threshold)
    
    Returns the close run in its final state after auto-transitions.
    """
    # Parse and validate period
    period_start, period_end = _parse_period(payload.period)
    
    # Compute unmatched count for the period
    reconcile_svc = ReconcileService(db)
    unmatched_txns = reconcile_svc.get_unmatched(period_start, period_end)
    unmatched_count = len(unmatched_txns)
    
    # Create close run (with auto-transitions)
    close_run_svc = CloseRunService(db)
    close_run = close_run_svc.create_close_run(
        period=payload.period,
        unmatched_count=unmatched_count,
    )
    
    db.commit()
    return CloseRunResponse.model_validate(close_run)


@router.post(
    "/{close_run_id}/finalize",
    response_model=CloseRunFinalizedResponse,
)
def finalize_close_run(
    close_run_id: UUID,
    db: Session = DbDep,
    idempotency_key: str = IdempotencyKeyDep,
) -> CloseRunFinalizedResponse:
    """Finalize a close run (transition REVIEWING → FINALIZED).
    
    Idempotency strategy:
    - If close run is already FINALIZED → replay 200 with existing report_json
      (same result regardless of idempotency key — finalization is a one-way
      operation, so the result is identical for any caller)
    - If close run is not yet finalized → proceed with transition
    
    Transition validation:
    - Re-verifies unmatched_count against threshold (transactions may have been
      reconciled since close run creation)
    - Only allows transition from REVIEWING → FINALIZED
    - Raises 409 (InvalidStateTransitionError) if:
        * Close run is in OPEN or RECONCILING status
        * Unmatched count exceeds threshold
        * Close run is already FAILED
    
    Report generation:
    - Computes total_inflow_cents (sum of positive transaction amounts)
    - Computes total_outflow_cents (sum of absolute values of negative amounts)
    - Builds narrative description
    
    Returns the finalized close run with report_json.
    """
    close_run_svc = CloseRunService(db)
    close_run = close_run_svc.get_close_run(close_run_id)
    
    # Idempotency check: if already finalized, replay with existing report
    if close_run.status == CloseRunStatus.FINALIZED:
        return CloseRunFinalizedResponse.model_validate(close_run)
    
    # Parse period to get date range for report computation
    period_start, period_end = _parse_period(close_run.period)
    
    # Re-verify unmatched count (may have changed since creation)
    reconcile_svc = ReconcileService(db)
    unmatched_txns = reconcile_svc.get_unmatched(period_start, period_end)
    fresh_unmatched_count = len(unmatched_txns)
    
    # Transition to FINALIZED (raises InvalidStateTransitionError if threshold exceeded)
    close_run = close_run_svc.transition(
        close_run_id=close_run_id,
        to_status=CloseRunStatus.FINALIZED,
        unmatched_count=fresh_unmatched_count,
    )
    
    # Build report_json: compute inflow/outflow totals from ALL transactions
    txn_repo = TransactionRepository(db)
    all_txns = txn_repo.get_by_period(period_start, period_end)
    
    total_inflow_cents = sum(txn.amount for txn in all_txns if txn.amount > 0)
    total_outflow_cents = sum(abs(txn.amount) for txn in all_txns if txn.amount < 0)
    
    # Determine narrative based on period month
    month_name = period_start.strftime("%B")  # e.g., "January"
    narrative = f"{month_name} close completed."
    
    report_json = {
        "total_inflow_cents": total_inflow_cents,
        "total_outflow_cents": total_outflow_cents,
        "narrative": narrative,
    }
    
    # Write audit event
    audit_repo = AuditEventRepository(db)
    audit_repo.create_generic(
        entity_type="close_run",
        entity_id=close_run.id,
        event_type="close_run_finalized",
        payload={
            "period": close_run.period,
            "unmatched_count": close_run.unmatched_count,
            "total_inflow_cents": total_inflow_cents,
            "total_outflow_cents": total_outflow_cents,
        },
    )
    
    # Store report in close run
    close_run.report_json = report_json
    db.flush()
    db.commit()
    
    return CloseRunFinalizedResponse.model_validate(close_run)


@router.get("/{close_run_id}", response_model=CloseRunResponse)
def get_close_run(
    close_run_id: UUID,
    db: Session = DbDep,
) -> CloseRunResponse:
    """Get a close run by ID."""
    close_run_svc = CloseRunService(db)
    close_run = close_run_svc.get_close_run(close_run_id)
    return CloseRunResponse.model_validate(close_run)


@router.get("", response_model=list[CloseRunResponse])
def list_close_runs(
    period: str | None = Query(None, pattern=r"^\d{4}-\d{2}$", description="YYYY-MM period filter"),
    db: Session = DbDep,
) -> list[CloseRunResponse]:
    """List close runs, optionally filtered by period."""
    close_run_repo = CloseRunRepository(db)
    
    if period:
        close_run = close_run_repo.get_by_period(period)
        return [CloseRunResponse.model_validate(close_run)] if close_run else []
    
    # No filter specified — return empty list (convenience endpoint)
    return []
