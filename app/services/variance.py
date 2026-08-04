"""Variance analysis service: compares budgeted vs actual spending per category.

The service does NOT commit. The caller (API route) owns the transaction
boundary and calls session.commit().

Amount-sign convention (canonical):
  Transaction.amount is integer cents, negative = outflow. Budgets represent
  planned spending (outflow) per category. Actuals for variance purposes =
  sum of abs(amount) for transactions where amount < 0 (outflows only) in
  the given category and period. Inflows (positive amounts, e.g. refunds or
  incoming transfers) do NOT count toward budget-vs-actual "spend."

Zero-budget category interpretation:
  Since BudgetLine.amount_cents has a CheckConstraint > 0, a zero-budget
  scenario can only arise for categories that have actual transactions but
  no corresponding BudgetLine. Such categories are skipped entirely (no
  division by zero, and unbudgeted spend is not a budget variance).

Thresholds (canonical from finance-domain spec):
  pct_variance = abs(actual_cents - budget_cents) / budget_cents
  Flagged:    pct_variance > 0.10
  Severity:   info     when pct_variance < 0.15
              warning  when 0.15 <= pct_variance <= 0.25
              critical when pct_variance > 0.25
"""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.metrics import variance_alerts_total
from app.models.enums import VarianceSeverity
from app.repositories.budget import BudgetRepository
from app.repositories.transaction import TransactionRepository
from app.repositories.variance_alert import VarianceAlertRepository
from app.services.exceptions import BudgetHasNoLinesError, BudgetNotFoundError


@dataclass
class VarianceResult:
    """Single category variance result, consumed by Task 4's API route."""

    category: str
    budget_cents: int
    actual_cents: int
    pct_variance: Decimal  # e.g. Decimal('0.101') for 10.1%
    severity: VarianceSeverity | None  # None if not flagged
    flagged: bool


class VarianceService:
    """Calculate budget-vs-actual variance per category and persist alerts.

    Combines calculation with persistence (writes a VarianceAlert row for
    each flagged category), consistent with how PaymentService and
    BudgetService also combine validation/calculation with persistence in
    this codebase. Does not commit; the caller owns the transaction
    boundary.

    Usage::

        service = VarianceService(session)
        results = service.calculate_variance(budget_id)
        session.commit()  # caller commits, service does not
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._budgets = BudgetRepository(session)
        self._transactions = TransactionRepository(session)
        self._variance_alerts = VarianceAlertRepository(session)

    def calculate_variance(self, budget_id: UUID) -> list[VarianceResult]:
        """Calculate variance for each budgeted category.

        Raises:
            BudgetNotFoundError: if ``budget_id`` does not exist.
            BudgetHasNoLinesError: defense-in-depth check when the budget
                has zero budget_lines (unreachable via the API which
                enforces non-empty lines at 422, but possible via direct
                DB manipulation or future callers).
        """
        budget = self._budgets.get_by_id(budget_id)
        if budget is None:
            raise BudgetNotFoundError(budget_id)

        if not budget.budget_lines:
            raise BudgetHasNoLinesError(budget_id)

        # Collect actual spend per category (outflows only, amount < 0)
        transactions = self._transactions.get_by_period(
            budget.period_start,
            budget.period_end,
        )
        actuals_by_category: dict[str, int] = {}
        for txn in transactions:
            if txn.amount < 0:  # outflow only
                actuals_by_category[txn.category] = actuals_by_category.get(
                    txn.category, 0
                ) + abs(txn.amount)

        results: list[VarianceResult] = []
        for line in budget.budget_lines:
            category = line.category
            budget_cents = line.amount_cents
            actual_cents = actuals_by_category.get(category, 0)

            pct_variance = Decimal(abs(actual_cents - budget_cents)) / Decimal(
                budget_cents
            )

            flagged = pct_variance > Decimal("0.10")

            severity: VarianceSeverity | None = None
            if flagged:
                if pct_variance < Decimal("0.15"):
                    severity = VarianceSeverity.INFO
                elif pct_variance <= Decimal("0.25"):
                    severity = VarianceSeverity.WARNING
                else:
                    severity = VarianceSeverity.CRITICAL

                # Persist a VarianceAlert for every flagged category
                self._variance_alerts.create(
                    budget_id=budget_id,
                    category=category,
                    severity=severity,
                    actual_cents=actual_cents,
                    budget_cents=budget_cents,
                    pct_variance=pct_variance,
                )

                # Business metric: increment after each alert creation (same code path as alert row)
                variance_alerts_total.labels(severity=severity.value).inc()

            results.append(
                VarianceResult(
                    category=category,
                    budget_cents=budget_cents,
                    actual_cents=actual_cents,
                    pct_variance=pct_variance,
                    severity=severity,
                    flagged=flagged,
                )
            )

        return results
