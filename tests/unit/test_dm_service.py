"""Unit tests for DmService logic."""
import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.orm import Session

from app.models.dm_job import DmJob, DmJobStatus
from app.models.rule import Rule
from app.utils.pseudogram_client import DmSendResult, DmStatusResult
from app.utils.retry import compute_backoff_delay, compute_next_retry_at, is_max_retries_exceeded
from app.core.config import settings


class TestRetryUtils:
    def test_compute_backoff_delay_attempt_0(self):
        delay = compute_backoff_delay(0, base_seconds=60)
        assert delay == 60

    def test_compute_backoff_delay_attempt_1(self):
        delay = compute_backoff_delay(1, base_seconds=60)
        assert delay == 120

    def test_compute_backoff_delay_attempt_2(self):
        delay = compute_backoff_delay(2, base_seconds=60)
        assert delay == 240

    def test_compute_backoff_delay_attempt_3(self):
        delay = compute_backoff_delay(3, base_seconds=60)
        assert delay == 480

    def test_compute_backoff_delay_attempt_4(self):
        delay = compute_backoff_delay(4, base_seconds=60)
        assert delay == 960

    def test_compute_next_retry_at_returns_future(self):
        future = compute_next_retry_at(0, base_seconds=60)
        assert future > datetime.now(timezone.utc)

    def test_is_max_retries_exceeded_false(self):
        assert is_max_retries_exceeded(0) is False

    def test_is_max_retries_exceeded_true(self):
        assert is_max_retries_exceeded(settings.max_retry_attempts) is True

    def test_is_max_retries_exceeded_boundary(self):
        assert is_max_retries_exceeded(settings.max_retry_attempts - 1) is False


class TestDmServiceJobProcessing:
    """Tests for DmService using sync SQLite session."""

    def _create_rule(self, db: Session) -> Rule:
        rule = Rule(
            id=uuid.uuid4(),
            keyword="PRICE",
            dm_message="Here is the price list",
            is_active=True,
        )
        db.add(rule)
        db.commit()
        return rule

    def _create_job(self, db: Session, rule: Rule) -> DmJob:
        job = DmJob(
            id=uuid.uuid4(),
            rule_id=rule.id,
            user_id="user-123",
            event_id="evt-abc",
            status=DmJobStatus.QUEUED,
            attempt_count=0,
        )
        db.add(job)
        db.commit()
        return job

    def test_process_job_success(self, sync_session: Session):
        """Successful DM send should mark job as DELIVERED."""
        from app.services.dm_service import DmService
        rule = self._create_rule(sync_session)
        job = self._create_job(sync_session, rule)

        service = DmService(sync_session)
        service.client = MagicMock()
        service.client.send_dm.return_value = DmSendResult(success=True, dm_id="dm-999")

        service.process_job(str(job.id))
        sync_session.refresh(job)

        assert job.status == DmJobStatus.DELIVERED
        assert job.dm_id == "dm-999"

    def test_process_job_rate_limited_schedules_retry(self, sync_session: Session):
        """429 should set job back to QUEUED with next_retry_at set."""
        from app.services.dm_service import DmService
        rule = self._create_rule(sync_session)
        job = self._create_job(sync_session, rule)

        service = DmService(sync_session)
        service.client = MagicMock()
        service.client.send_dm.return_value = DmSendResult(
            rate_limited=True, error_message="Rate limited"
        )

        service.process_job(str(job.id))
        sync_session.refresh(job)

        assert job.status == DmJobStatus.QUEUED
        assert job.next_retry_at is not None
        assert job.attempt_count == 1

    def test_process_job_permanent_failure(self, sync_session: Session):
        """400 should mark job as FAILED."""
        from app.services.dm_service import DmService
        rule = self._create_rule(sync_session)
        job = self._create_job(sync_session, rule)

        service = DmService(sync_session)
        service.client = MagicMock()
        service.client.send_dm.return_value = DmSendResult(
            permanent_failure=True, error_message="Bad request"
        )

        service.process_job(str(job.id))
        sync_session.refresh(job)

        assert job.status == DmJobStatus.FAILED
        assert job.error_message == "Bad request"

    def test_process_job_max_retries_exceeded(self, sync_session: Session):
        """Job exceeding max retries should be marked FAILED without calling API."""
        from app.services.dm_service import DmService
        rule = self._create_rule(sync_session)

        job = DmJob(
            id=uuid.uuid4(),
            rule_id=rule.id,
            user_id="user-123",
            event_id="evt-abc",
            status=DmJobStatus.QUEUED,
            attempt_count=settings.max_retry_attempts,  # Already at max
        )
        sync_session.add(job)
        sync_session.commit()

        service = DmService(sync_session)
        service.client = MagicMock()

        service.process_job(str(job.id))
        sync_session.refresh(job)

        assert job.status == DmJobStatus.FAILED
        service.client.send_dm.assert_not_called()

    def test_process_job_cancelled_skipped(self, sync_session: Session):
        """Cancelled jobs should not be processed."""
        from app.services.dm_service import DmService
        rule = self._create_rule(sync_session)

        job = DmJob(
            id=uuid.uuid4(),
            rule_id=rule.id,
            user_id="user-123",
            event_id="evt-abc",
            status=DmJobStatus.CANCELLED,
            attempt_count=0,
        )
        sync_session.add(job)
        sync_session.commit()

        service = DmService(sync_session)
        service.client = MagicMock()

        service.process_job(str(job.id))

        service.client.send_dm.assert_not_called()

    def test_process_job_not_found(self, sync_session: Session):
        """Non-existent job ID should not raise."""
        from app.services.dm_service import DmService
        service = DmService(sync_session)
        service.process_job(str(uuid.uuid4()))  # Should not raise
