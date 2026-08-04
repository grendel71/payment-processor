"""Budget service: creation with period validation, duplicate detection, idempotency.

The service does NOT commit. The caller (API route) owns the transaction
boundary and calls session.commit().
"""

from datetime import date
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.models.budget import Budget
from app.repositories.audit_event import AuditEventRepository
from app.repositories.budget import BudgetRepository
from app.services.exceptions import (
    BudgetNotFoundError,
    BudgetPeriodInvalidError,
    DuplicateBudgetError,
    IdempotencyConflictError,
)


class BudgetService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._budgets = BudgetRepository(session)
        self._audit = AuditEventRepository(session)

    def create_budget(
        self,
        *,
        idempotency_key: str,
        period_start: date,
        period_end: date,
        lines: list[dict[str, str | int]],
    ) -> tuple[Budget, bool]:
        """Create a budget or replay an existing idempotent request.

        Returns (budget, newly_created). Raises BudgetPeriodInvalidError
        if period ordering is invalid, DuplicateBudgetError if a budget
        already exists for the same period, and IdempotencyConflictError
        if an idempotent replay has mismatched fields.
        """
        # Validate period ordering
        if period_end < period_start:
            raise BudgetPeriodInvalidError(
                period_start=str(period_start),
                period_end=str(period_end),
            )

        # Check idempotency
        existing = self._budgets.get_by_idempotency(idempotency_key)
        if existing is not None:
            # Compare relevant fields to detect conflicts
            lines_match = self._lines_equal(existing.budget_lines, lines)
            if (
                existing.period_start != period_start
                or existing.period_end != period_end
                or not lines_match
            ):
                raise IdempotencyConflictError(idempotency_key)
            return existing, False

        # Check for overlapping budget periods
        overlapping = self._budgets.get_overlapping(period_start, period_end)
        if overlapping:
            raise DuplicateBudgetError(
                period_start=str(period_start),
                period_end=str(period_end),
            )

        # Create
        budget = self._budgets.create(
            id=uuid4(),
            idempotency_key=idempotency_key,
            period_start=period_start,
            period_end=period_end,
            lines=lines,
        )

        # Audit
        self._audit.create_generic(
            entity_type="budget",
            entity_id=budget.id,
            event_type="budget_created",
            payload={
                "period_start": str(period_start),
                "period_end": str(period_end),
                "line_count": len(lines),
                "total_cents": sum(int(line["amount_cents"]) for line in lines),
            },
        )

        return budget, True

    def get_budget(self, budget_id: UUID) -> Budget:
        """Get budget by ID, raise BudgetNotFoundError if not found."""
        budget = self._budgets.get_by_id(budget_id)
        if budget is None:
            raise BudgetNotFoundError(budget_id)
        return budget

    @staticmethod
    def _lines_equal(db_lines: list, request_lines: list[dict[str, str | int]]) -> bool:
        """Compare existing BudgetLine objects with request line dicts.

        Comparison is order-independent: lines are sorted by category
        before comparison.
        """
        if len(db_lines) != len(request_lines):
            return False
        db_sorted = sorted(
            [(bl.category, bl.amount_cents) for bl in db_lines],
            key=lambda x: x[0],
        )
        req_sorted = sorted(
            [
                (str(line["category"]), int(line["amount_cents"]))
                for line in request_lines
            ],
            key=lambda x: x[0],
        )
        return db_sorted == req_sorted
