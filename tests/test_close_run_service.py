"""Unit tests for CloseRunService: state machine transitions, threshold gates, audit events.

Tests call the service directly against the real test Postgres DB -- no mocks.
"""
from uuid import UUID, uuid4

import pytest

from app.models.enums import AuditEventType, CloseRunStatus
from app.repositories.audit_event import AuditEventRepository
from app.repositories.close_run import CloseRunRepository
from app.services.close_run import CloseRunService
from app.services.exceptions import CloseRunNotFoundError, InvalidStateTransitionError


# ---------------------------------------------------------------------------
# Test: create close run with auto-transitions (under threshold)
# ---------------------------------------------------------------------------
class TestCreateCloseRun:
    def test_create_under_threshold_auto_advances_to_reviewing(self, db):
        """Create with unmatched <= 5: auto-advances open → reconciling → reviewing."""
        service = CloseRunService(db)
        close_run = service.create_close_run(period="2026-07", unmatched_count=3)

        assert close_run.period == "2026-07"
        assert close_run.status == CloseRunStatus.REVIEWING
        assert close_run.unmatched_count == 3

        # Verify audit events for both transitions
        from app.models.audit_event import AuditEvent
        events = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.entity_type == "close_run",
                AuditEvent.entity_id == close_run.id,
            )
            .order_by(AuditEvent.created_at)
            .all()
        )
        # Should have 2 transition events: open→reconciling, reconciling→reviewing
        assert len(events) == 2
        assert events[0].payload["from_status"] == CloseRunStatus.OPEN.value
        assert events[0].payload["to_status"] == CloseRunStatus.RECONCILING.value
        assert events[1].payload["from_status"] == CloseRunStatus.RECONCILING.value
        assert events[1].payload["to_status"] == CloseRunStatus.REVIEWING.value

    def test_create_at_threshold_auto_advances_to_reviewing(self, db):
        """Create with unmatched = 5 (exactly at threshold): auto-advances to reviewing."""
        service = CloseRunService(db)
        close_run = service.create_close_run(period="2026-08", unmatched_count=5)

        assert close_run.status == CloseRunStatus.REVIEWING
        assert close_run.unmatched_count == 5

    def test_create_over_threshold_stops_at_reconciling(self, db):
        """Create with unmatched = 6 (over threshold): stops at reconciling, does not auto-advance."""
        service = CloseRunService(db)
        close_run = service.create_close_run(period="2026-09", unmatched_count=6)

        assert close_run.status == CloseRunStatus.RECONCILING
        assert close_run.unmatched_count == 6


# ---------------------------------------------------------------------------
# Test: legal state transitions
# ---------------------------------------------------------------------------
class TestLegalTransitions:
    def test_open_to_reconciling(self, db):
        """Transition open → reconciling is legal."""
        # Create a close run in OPEN status (we'll need to create it directly via repo to avoid auto-transition)
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2026-10",
            status=CloseRunStatus.OPEN,
            unmatched_count=0,
        )
        
        service = CloseRunService(db)
        updated = service.transition(close_run.id, CloseRunStatus.RECONCILING)
        
        assert updated.status == CloseRunStatus.RECONCILING

    def test_reconciling_to_reviewing_under_threshold(self, db):
        """Transition reconciling → reviewing is legal when unmatched <= 5."""
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2026-11",
            status=CloseRunStatus.RECONCILING,
            unmatched_count=4,
        )
        
        service = CloseRunService(db)
        updated = service.transition(close_run.id, CloseRunStatus.REVIEWING, unmatched_count=4)
        
        assert updated.status == CloseRunStatus.REVIEWING
        assert updated.unmatched_count == 4

    def test_reconciling_to_reviewing_at_threshold(self, db):
        """Transition reconciling → reviewing is legal when unmatched = 5 exactly."""
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2026-12",
            status=CloseRunStatus.RECONCILING,
            unmatched_count=5,
        )
        
        service = CloseRunService(db)
        updated = service.transition(close_run.id, CloseRunStatus.REVIEWING, unmatched_count=5)
        
        assert updated.status == CloseRunStatus.REVIEWING

    def test_reconciling_to_failed(self, db):
        """Transition reconciling → failed is legal."""
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2027-01",
            status=CloseRunStatus.RECONCILING,
            unmatched_count=10,
        )
        
        service = CloseRunService(db)
        updated = service.transition(close_run.id, CloseRunStatus.FAILED)
        
        assert updated.status == CloseRunStatus.FAILED

    def test_reviewing_to_finalized(self, db):
        """Transition reviewing → finalized is legal."""
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2027-02",
            status=CloseRunStatus.REVIEWING,
            unmatched_count=2,
        )
        
        service = CloseRunService(db)
        updated = service.transition(close_run.id, CloseRunStatus.FINALIZED)
        
        assert updated.status == CloseRunStatus.FINALIZED

    def test_reviewing_to_failed(self, db):
        """Transition reviewing → failed is legal."""
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2027-03",
            status=CloseRunStatus.REVIEWING,
            unmatched_count=1,
        )
        
        service = CloseRunService(db)
        updated = service.transition(close_run.id, CloseRunStatus.FAILED)
        
        assert updated.status == CloseRunStatus.FAILED


# ---------------------------------------------------------------------------
# Test: illegal state transitions
# ---------------------------------------------------------------------------
class TestIllegalTransitions:
    def test_open_to_finalized_is_illegal(self, db):
        """Cannot transition open → finalized directly."""
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2027-04",
            status=CloseRunStatus.OPEN,
            unmatched_count=0,
        )
        
        service = CloseRunService(db)
        with pytest.raises(InvalidStateTransitionError) as exc_info:
            service.transition(close_run.id, CloseRunStatus.FINALIZED)
        
        assert exc_info.value.current == CloseRunStatus.OPEN.value
        assert CloseRunStatus.FINALIZED.value in exc_info.value.attempted

    def test_finalized_to_reviewing_is_illegal(self, db):
        """Cannot transition from terminal state finalized → reviewing."""
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2027-05",
            status=CloseRunStatus.FINALIZED,
            unmatched_count=0,
        )
        
        service = CloseRunService(db)
        with pytest.raises(InvalidStateTransitionError) as exc_info:
            service.transition(close_run.id, CloseRunStatus.REVIEWING)
        
        assert exc_info.value.current == CloseRunStatus.FINALIZED.value

    def test_failed_to_reconciling_is_illegal(self, db):
        """Cannot transition from terminal state failed → reconciling."""
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2027-06",
            status=CloseRunStatus.FAILED,
            unmatched_count=20,
        )
        
        service = CloseRunService(db)
        with pytest.raises(InvalidStateTransitionError) as exc_info:
            service.transition(close_run.id, CloseRunStatus.RECONCILING)
        
        assert exc_info.value.current == CloseRunStatus.FAILED.value


# ---------------------------------------------------------------------------
# Test: threshold gate for reconciling → reviewing
# ---------------------------------------------------------------------------
class TestThresholdGate:
    def test_reconciling_to_reviewing_blocked_when_over_threshold(self, db):
        """Transition reconciling → reviewing is blocked when unmatched > 5."""
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2027-07",
            status=CloseRunStatus.RECONCILING,
            unmatched_count=6,
        )
        
        service = CloseRunService(db)
        with pytest.raises(InvalidStateTransitionError) as exc_info:
            service.transition(close_run.id, CloseRunStatus.REVIEWING, unmatched_count=6)
        
        # Error message should indicate threshold gate
        assert "6" in str(exc_info.value)
        assert "threshold" in str(exc_info.value).lower() or "unmatched" in str(exc_info.value).lower()


# ---------------------------------------------------------------------------
# Test: audit events on transitions
# ---------------------------------------------------------------------------
class TestAuditEvents:
    def test_audit_event_written_on_transition(self, db):
        """Every transition writes a CLOSE_RUN_TRANSITIONED audit event."""
        repo = CloseRunRepository(db)
        close_run = repo.create(
            id=uuid4(),
            period="2027-08",
            status=CloseRunStatus.RECONCILING,
            unmatched_count=3,
        )
        
        service = CloseRunService(db)
        service.transition(close_run.id, CloseRunStatus.REVIEWING, unmatched_count=3)
        
        # Query audit events
        audit_repo = AuditEventRepository(db)
        from app.models.audit_event import AuditEvent
        events = (
            db.query(AuditEvent)
            .filter(
                AuditEvent.entity_type == "close_run",
                AuditEvent.entity_id == close_run.id,
                AuditEvent.event_type == AuditEventType.CLOSE_RUN_TRANSITIONED,
            )
            .all()
        )
        
        assert len(events) >= 1
        # Check payload contains from/to
        event = events[-1]  # most recent
        assert event.payload["from_status"] == CloseRunStatus.RECONCILING.value
        assert event.payload["to_status"] == CloseRunStatus.REVIEWING.value


# ---------------------------------------------------------------------------
# Test: period uniqueness
# ---------------------------------------------------------------------------
class TestPeriodUniqueness:
    def test_cannot_create_duplicate_period(self, db):
        """Cannot create two close runs for the same period."""
        service = CloseRunService(db)
        service.create_close_run(period="2027-09", unmatched_count=2)
        
        # Attempt to create another for same period
        from sqlalchemy.exc import IntegrityError
        with pytest.raises(IntegrityError):
            service.create_close_run(period="2027-09", unmatched_count=1)


# ---------------------------------------------------------------------------
# Test: CloseRunNotFoundError
# ---------------------------------------------------------------------------
class TestCloseRunNotFound:
    def test_get_close_run_raises_for_nonexistent_id(self, db):
        """Service raises CloseRunNotFoundError when close run does not exist."""
        service = CloseRunService(db)
        fake_id = uuid4()
        
        with pytest.raises(CloseRunNotFoundError) as exc_info:
            service.get_close_run(fake_id)
        
        assert exc_info.value.close_run_id == fake_id

    def test_transition_raises_for_nonexistent_id(self, db):
        """Transition raises CloseRunNotFoundError when close run does not exist."""
        service = CloseRunService(db)
        fake_id = uuid4()
        
        with pytest.raises(CloseRunNotFoundError):
            service.transition(fake_id, CloseRunStatus.REVIEWING)
