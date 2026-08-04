"""Variance analysis API routes.

POST /variance/analyze  —  compute variance, generate hypotheses for flagged
categories, persist AuditEvents, return alerts.

Thin route → service → commit → serialize, consistent with codebase patterns.
"""

from fastapi import APIRouter, Response, status
from sqlalchemy.orm import Session

from app.api.deps import DbDep, IdempotencyKeyDep
from app.repositories.audit_event import AuditEventRepository
from app.repositories.transaction import TransactionRepository
from app.schemas.variance import (
    VarianceAlertItem,
    VarianceAnalyzeRequest,
    VarianceAnalyzeResponse,
)
from app.services.exceptions import BudgetNotFoundError, IdempotencyConflictError
from app.services.variance import VarianceService
from app.services.variance_hypothesis import generate_hypothesis

router = APIRouter(prefix="/variance", tags=["variance"])


@router.post(
    "/analyze",
    response_model=VarianceAnalyzeResponse,
    status_code=status.HTTP_200_OK,
)
def analyze_variance(
    payload: VarianceAnalyzeRequest,
    response: Response,  # noqa: ARG001 — kept for future status overriding
    db: Session = DbDep,
    idempotency_key: str = IdempotencyKeyDep,
) -> VarianceAnalyzeResponse:
    """Compute variance, generate hypotheses for flagged categories, persist AuditEvents.

    Idempotent: same Idempotency-Key + same budget_id replays without
    creating duplicate AuditEvent rows.  Same key + different budget_id
    returns 409.
    """
    budget_id = payload.budget_id
    audit_repo = AuditEventRepository(db)

    # --- Idempotency check ---
    existing_events = audit_repo.find_by_event_type_and_payload_key(
        event_type="variance_analysis",
        payload_key="idempotency_key",
        payload_value=idempotency_key,
    )
    if existing_events:
        if existing_events[0].entity_id != budget_id:
            raise IdempotencyConflictError(idempotency_key)
        # Replay: return existing results without creating new AuditEvents
        return _build_replay_response(existing_events)

    # --- Compute variance (also persists VarianceAlert rows) ---
    try:
        results = VarianceService(db).calculate_variance(budget_id)
    except BudgetNotFoundError:
        # Re-raise; already handled by main.py's exception handler → 404
        raise

    # --- Generate hypotheses for flagged categories only ---
    tx_repo = TransactionRepository(db)
    # Fetch the budget to get period boundaries for transaction filtering
    from app.repositories.budget import BudgetRepository

    budget = BudgetRepository(db).get_by_id(budget_id)
    # budget is guaranteed to exist (calculate_variance would have raised
    # BudgetNotFoundError otherwise)
    all_period_txns = tx_repo.get_by_period(budget.period_start, budget.period_end)

    alerts: list[VarianceAlertItem] = []
    for r in results:
        if not r.flagged:
            continue

        # Filter transactions for this category (outflows only, just like VarianceService)
        cat_txns = [
            t for t in all_period_txns if t.category == r.category and t.amount < 0
        ]

        hypothesis = generate_hypothesis(
            category=r.category,
            severity=r.severity,
            budget_cents=r.budget_cents,
            actual_cents=r.actual_cents,
            pct_variance=r.pct_variance,
            category_transactions=cat_txns,
        )

        # Persist AuditEvent for this flagged category
        audit_repo.create_generic(
            entity_type="budget",
            entity_id=budget_id,
            event_type="variance_analysis",
            payload={
                "category": r.category,
                "severity": r.severity.value,
                "hypothesis": hypothesis,
                "idempotency_key": idempotency_key,
            },
        )

        alerts.append(
            VarianceAlertItem(
                category=r.category,
                severity=r.severity.value,
                hypothesis=hypothesis,
            )
        )

    db.commit()
    return VarianceAnalyzeResponse(alerts=alerts)


def _build_replay_response(events: list) -> VarianceAnalyzeResponse:
    """Build response from existing variance_analysis AuditEvent rows."""
    alerts: list[VarianceAlertItem] = []
    for event in events:
        p = event.payload
        alerts.append(
            VarianceAlertItem(
                category=p["category"],
                severity=p["severity"],
                hypothesis=p["hypothesis"],
            )
        )
    return VarianceAnalyzeResponse(alerts=alerts)
