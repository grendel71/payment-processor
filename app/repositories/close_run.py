"""CloseRun repository: thin CRUD operations."""
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.close_run import CloseRun
from app.models.enums import CloseRunStatus


class CloseRunRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        id: UUID,
        period: str,
        status: CloseRunStatus,
        unmatched_count: int,
        report_json: dict | None = None,
    ) -> CloseRun:
        close_run = CloseRun(
            id=id,
            period=period,
            status=status,
            unmatched_count=unmatched_count,
            report_json=report_json,
        )
        self._session.add(close_run)
        self._session.flush()
        return close_run

    def get_by_id(self, close_run_id: UUID) -> CloseRun | None:
        return self._session.get(CloseRun, close_run_id)

    def get_by_period(self, period: str) -> CloseRun | None:
        return (
            self._session.query(CloseRun)
            .filter_by(period=period)
            .first()
        )
