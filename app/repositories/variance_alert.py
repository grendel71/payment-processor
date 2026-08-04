"""VarianceAlert repository: data access for variance alert persistence."""

from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.models.enums import VarianceSeverity
from app.models.variance_alert import VarianceAlert


class VarianceAlertRepository:
    """Thin repository for VarianceAlert persistence.

    Follows the same pattern as BudgetRepository: adds the ORM object
    to the session and flushes so the caller can see the generated IDs.
    Does NOT commit -- the caller owns the transaction boundary.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        budget_id: UUID,
        category: str,
        severity: VarianceSeverity,
        actual_cents: int,
        budget_cents: int,
        pct_variance: Decimal,
    ) -> VarianceAlert:
        alert = VarianceAlert(
            id=uuid4(),
            budget_id=budget_id,
            category=category,
            severity=severity,
            actual_cents=actual_cents,
            budget_cents=budget_cents,
            pct_variance=pct_variance,
        )
        self._session.add(alert)
        self._session.flush()
        return alert
