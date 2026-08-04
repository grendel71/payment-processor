"""CloseRun service: state machine transitions, threshold gates, audit events.

The service does NOT commit. The caller (API route) owns the transaction
boundary and calls session.commit().
"""

import os
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.metrics import close_runs_total, close_unmatched_transactions
from app.models.close_run import CloseRun
from app.models.enums import CloseRunStatus
from app.repositories.audit_event import AuditEventRepository
from app.repositories.close_run import CloseRunRepository
from app.services.exceptions import CloseRunNotFoundError, InvalidStateTransitionError


class CloseRunService:
    """Close run state machine with threshold-based auto-transitions."""

    CLOSE_UNMATCHED_THRESHOLD = int(os.getenv("CLOSE_UNMATCHED_THRESHOLD", "5"))

    # Immutable transition table: maps each status to its valid next states
    _TRANSITIONS: dict[CloseRunStatus, set[CloseRunStatus]] = {
        CloseRunStatus.OPEN: {CloseRunStatus.RECONCILING},
        CloseRunStatus.RECONCILING: {CloseRunStatus.REVIEWING, CloseRunStatus.FAILED},
        CloseRunStatus.REVIEWING: {CloseRunStatus.FINALIZED, CloseRunStatus.FAILED},
        # FINALIZED and FAILED are terminal — no outgoing transitions
        CloseRunStatus.FINALIZED: set(),
        CloseRunStatus.FAILED: set(),
    }

    def __init__(self, session: Session) -> None:
        self._session = session
        self._close_runs = CloseRunRepository(session)
        self._audit = AuditEventRepository(session)

    def create_close_run(self, period: str, unmatched_count: int) -> CloseRun:
        """Create a close run for a period. Auto-advances: open → reconciling → reviewing (if under threshold).

        Args:
            period: YYYY-MM format (e.g., "2026-07")
            unmatched_count: Number of unmatched transactions

        Returns:
            CloseRun in final state after auto-transitions

        Raises:
            IntegrityError: If period already exists (unique constraint)
        """
        # Create with status=OPEN
        close_run = self._close_runs.create(
            id=uuid4(),
            period=period,
            status=CloseRunStatus.OPEN,
            unmatched_count=unmatched_count,
        )

        # Auto-transition: OPEN → RECONCILING
        close_run = self._execute_transition(
            close_run, CloseRunStatus.RECONCILING, unmatched_count
        )

        # Auto-transition: RECONCILING → REVIEWING if under threshold
        if unmatched_count <= self.CLOSE_UNMATCHED_THRESHOLD:
            close_run = self._execute_transition(
                close_run, CloseRunStatus.REVIEWING, unmatched_count
            )

        # Business metric: set the unmatched-transaction gauge for the period
        close_unmatched_transactions.labels(period=period).set(unmatched_count)

        return close_run

    def transition(
        self,
        close_run_id: UUID,
        to_status: CloseRunStatus,
        unmatched_count: int | None = None,
    ) -> CloseRun:
        """Validate and execute a state transition.

        Args:
            close_run_id: Close run to transition
            to_status: Target status
            unmatched_count: Optional updated unmatched count (required for reconciling→reviewing)

        Returns:
            Updated CloseRun

        Raises:
            CloseRunNotFoundError: If close run doesn't exist
            InvalidStateTransitionError: If transition is illegal or threshold not met
        """
        close_run = self.get_close_run(close_run_id)

        # Validate transition is legal
        if to_status not in self._TRANSITIONS[close_run.status]:
            raise InvalidStateTransitionError(
                payment_id=close_run_id,
                current=close_run.status.value,
                attempted=f"transition to {to_status.value}",
                entity_type="close_run",
            )

        # Special validation: RECONCILING → REVIEWING requires threshold check
        if (
            close_run.status == CloseRunStatus.RECONCILING
            and to_status == CloseRunStatus.REVIEWING
        ):
            count = (
                unmatched_count
                if unmatched_count is not None
                else close_run.unmatched_count
            )
            if count > self.CLOSE_UNMATCHED_THRESHOLD:
                raise InvalidStateTransitionError(
                    payment_id=close_run_id,
                    current=close_run.status.value,
                    attempted=f"transition to {to_status.value} with {count} unmatched (threshold {self.CLOSE_UNMATCHED_THRESHOLD})",
                    entity_type="close_run",
                )

        return self._execute_transition(close_run, to_status, unmatched_count)

    def get_close_run(self, close_run_id: UUID) -> CloseRun:
        """Get by ID, raise CloseRunNotFoundError if missing."""
        close_run = self._close_runs.get_by_id(close_run_id)
        if close_run is None:
            raise CloseRunNotFoundError(close_run_id)
        return close_run

    def _execute_transition(
        self,
        close_run: CloseRun,
        to_status: CloseRunStatus,
        unmatched_count: int | None = None,
    ) -> CloseRun:
        """Execute a state transition and write audit event.

        This is an internal method that assumes validation has already occurred.
        """
        from_status = close_run.status

        # Update status
        close_run.status = to_status
        if unmatched_count is not None:
            close_run.unmatched_count = unmatched_count
        self._session.flush()

        # Business metric: increment close-run transition counter (same code path as AuditEvent)
        close_runs_total.labels(status=to_status.value).inc()

        # Write audit event
        self._audit.create_generic(
            entity_type="close_run",
            entity_id=close_run.id,
            event_type="close_run_transitioned",
            payload={
                "from_status": from_status.value,
                "to_status": to_status.value,
                "unmatched_count": close_run.unmatched_count,
            },
        )

        return close_run
