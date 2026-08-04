"""Budget repository: data access for the Budget aggregate."""

from datetime import date
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.models.budget import Budget, BudgetLine
from app.models.enums import BudgetStatus


class BudgetRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        id: UUID,
        idempotency_key: str,
        period_start: date,
        period_end: date,
        lines: list[dict[str, str | int]],
    ) -> Budget:
        budget = Budget(
            id=id,
            idempotency_key=idempotency_key,
            period_start=period_start,
            period_end=period_end,
            status=BudgetStatus.ACTIVE,
        )
        self._session.add(budget)

        for line in lines:
            bl = BudgetLine(
                id=uuid4(),
                budget_id=id,
                category=str(line["category"]),
                amount_cents=int(line["amount_cents"]),
            )
            self._session.add(bl)

        self._session.flush()
        return budget

    def get_by_id(self, budget_id: UUID) -> Budget | None:
        return self._session.get(Budget, budget_id)

    def get_by_idempotency(self, idempotency_key: str) -> Budget | None:
        return (
            self._session.query(Budget)
            .filter_by(idempotency_key=idempotency_key)
            .one_or_none()
        )

    def get_overlapping(self, period_start: date, period_end: date) -> list[Budget]:
        """Return budgets whose period overlaps with [period_start, period_end] (inclusive).

        Two date ranges [a_start, a_end] and [b_start, b_end] overlap when:
            a_start <= b_end AND a_end >= b_start
        """
        return (
            self._session.query(Budget)
            .filter(
                Budget.period_start <= period_end,
                Budget.period_end >= period_start,
            )
            .all()
        )
