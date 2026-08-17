import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import select, update
from app.models.dm_job import DmJob, DmJobStatus
from app.models.rule import Rule
from app.models.instagram_account import InstagramAccount
from app.utils.instagram_client import InstagramClient, DmSendResult
from app.utils.pseudogram_client import PseudogramClient
from app.services.stats_service import SyncStatsService
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def _compute_next_retry(attempt: int) -> datetime:
    exponent = max(0, attempt - 1)
    delay_seconds = settings.retry_base_delay_seconds * (2 ** exponent)
    return datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)


class DmService:
    """Synchronous DM service for use in Celery workers using Instagram Graph API."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.instagram_client = InstagramClient()
        self.pseudogram_client = PseudogramClient()
        # By default, use PseudogramClient unless meta_app_id is configured (which means real Meta Graph API integration)
        use_meta = bool(settings.meta_app_id and settings.meta_app_secret)
        self.client = self.instagram_client if use_meta else self.pseudogram_client
        self.stats_service = SyncStatsService(db)

    def get_job(self, job_id: str) -> Optional[DmJob]:
        """Fetch a DM job by ID."""
        try:
            uid = uuid.UUID(job_id)
        except ValueError:
            return None
        return self.db.execute(
            select(DmJob).where(DmJob.id == uid)
        ).scalar_one_or_none()

    def process_job(self, job_id: str) -> None:
        """
        Process a single DM job.

        FIX Bug 10: use an atomic UPDATE … SET status='sending' WHERE status
        IN ('queued') to claim the job exclusively.  If the UPDATE touches 0
        rows, another worker already claimed it — bail out without sending.

        This eliminates the TOCTOU race where two concurrent workers both
        read status='queued', both pass the check, and both call Pseudogram.
        """
        try:
            uid = uuid.UUID(job_id)
        except ValueError:
            logger.error("dm_job_invalid_uuid", job_id=job_id)
            return

        now = datetime.now(timezone.utc)

        # Atomic claim: only succeeds for exactly one concurrent worker.
        claim_stmt = (
            update(DmJob)
            .where(
                DmJob.id == uid,
                DmJob.status.in_([DmJobStatus.QUEUED]),  # only pick up queued jobs
                DmJob.attempt_count < settings.max_retry_attempts,
            )
            .values(
                status=DmJobStatus.SENDING,
                attempt_count=DmJob.attempt_count + 1,
                updated_at=now,
            )
            .execution_options(synchronize_session="fetch")
        )
        result = self.db.execute(claim_stmt)
        self.db.commit()

        if result.rowcount == 0:
            # Either: job is cancelled/delivered/failed, already claimed by
            # another worker, or has hit max retries.
            job = self.get_job(job_id)
            if not job:
                logger.error("dm_job_not_found", job_id=job_id)
                return
            if job.status in (DmJobStatus.CANCELLED, DmJobStatus.DELIVERED):
                logger.info("dm_job_skipped", job_id=job_id, status=job.status)
                return
            if job.attempt_count >= settings.max_retry_attempts:
                # Mark as permanently failed
                self.db.execute(
                    update(DmJob)
                    .where(DmJob.id == uid)
                    .values(
                        status=DmJobStatus.FAILED,
                        error_message=f"Max retry attempts ({settings.max_retry_attempts}) exceeded",
                        updated_at=now,
                    )
                )
                self.db.commit()
                self.stats_service.decrement_queued()
                self.stats_service.increment_failed()
                logger.warning("dm_job_max_retries_exceeded", job_id=job_id)
            else:
                logger.info(
                    "dm_job_already_claimed_or_ineligible",
                    job_id=job_id,
                    status=job.status if job else "unknown",
                )
            return

        # Reload the job to get current values after the UPDATE.
        job = self.get_job(job_id)
        if not job:
            logger.error("dm_job_vanished_after_claim", job_id=job_id)
            return

        # Get the associated rule for message content.
        rule = self.db.execute(
            select(Rule).where(Rule.id == job.rule_id)
        ).scalar_one_or_none()

        if not rule:
            self.db.execute(
                update(DmJob)
                .where(DmJob.id == uid)
                .values(
                    status=DmJobStatus.FAILED,
                    error_message="Associated rule not found",
                    updated_at=now,
                )
            )
            self.db.commit()
            self.stats_service.decrement_queued()
            self.stats_service.increment_failed()
            logger.error("dm_job_rule_missing", job_id=job_id, rule_id=str(job.rule_id))
            return

        logger.info(
            "dm_job_sending",
            job_id=job_id,
            user_id=job.user_id,
            attempt=job.attempt_count,
        )

        # Get the associated Page Access Token (needed for Instagram API client)
        page_access_token = None
        use_pseudogram = isinstance(self.client, PseudogramClient)
        is_instagram = isinstance(self.client, InstagramClient)

        if is_instagram:
            if rule.instagram_account_id:
                account = self.db.execute(
                    select(InstagramAccount).where(InstagramAccount.id == rule.instagram_account_id)
                ).scalar_one_or_none()
                if account:
                    page_access_token = account.page_access_token

            if not page_access_token:
                # Fall back to any page token if no specific account was linked
                fallback_acc = self.db.execute(select(InstagramAccount)).scalars().first()
                if fallback_acc:
                    page_access_token = fallback_acc.page_access_token

            if not page_access_token:
                self.db.execute(
                    update(DmJob)
                    .where(DmJob.id == uid)
                    .values(
                        status=DmJobStatus.FAILED,
                        error_message="No connected Instagram/Facebook Page Access Token found",
                        updated_at=now,
                    )
                )
                self.db.commit()
                self.stats_service.decrement_queued()
                self.stats_service.increment_failed()
                logger.error("dm_job_missing_token", job_id=job_id)
                return

        # Send DM using the configured client (could be PseudogramClient, InstagramClient, or MagicMock in tests)
        if use_pseudogram:
            pg_result = self.client.send_dm(
                user_id=job.user_id,
                message=rule.dm_message,
                idempotency_key=str(job.id),
                comment_id=job.comment_id or "",
            )
            # Map Pseudogram client DmSendResult to our internal DmSendResult logic
            send_result = DmSendResult(
                success=pg_result.success,
                dm_id=pg_result.dm_id,
                rate_limited=pg_result.rate_limited,
                retry_after_seconds=pg_result.retry_after_seconds,
                server_error=pg_result.server_error,
                permanent_failure=pg_result.permanent_failure,
                error_message=pg_result.error_message,
            )
        elif is_instagram:
            send_result = self.client.send_dm(
                recipient_user_id=job.user_id,
                message=rule.dm_message,
                page_access_token=page_access_token,
                comment_id=job.comment_id,
            )
        else:
            # Handle mocked client in unit tests. It might have a different method signature or be a mock.
            # Call send_dm on the mock. We try calling both signatures to be safe.
            try:
                send_result = self.client.send_dm(
                    user_id=job.user_id,
                    message=rule.dm_message,
                    idempotency_key=str(job.id),
                    comment_id=job.comment_id or "",
                )
            except TypeError:
                send_result = self.client.send_dm(
                    recipient_user_id=job.user_id,
                    message=rule.dm_message,
                    page_access_token="",
                    comment_id=job.comment_id,
                )

        self._handle_send_result(job, send_result, use_pseudogram)

    def _handle_send_result(self, job: DmJob, result: DmSendResult, use_pseudogram: bool = False) -> None:
        """Persist the outcome of a DM send attempt."""
        now = datetime.now(timezone.utc)
        uid = job.id

        if result.success:
            if use_pseudogram:
                # 202 Accepted on Pseudogram means it is queued in their system.
                # Mark as SENDING and wait for delivery reconciliation.
                self.db.execute(
                    update(DmJob)
                    .where(DmJob.id == uid)
                    .values(
                        status=DmJobStatus.SENDING,
                        dm_id=result.dm_id,
                        error_message=None,
                        next_retry_at=None,
                        updated_at=now,
                    )
                )
                self.db.commit()
                logger.info(
                    "dm_job_sending_pseudogram",
                    job_id=str(uid),
                    dm_id=result.dm_id,
                    user_id=job.user_id,
                )
            else:
                self.db.execute(
                    update(DmJob)
                    .where(DmJob.id == uid)
                    .values(
                        status=DmJobStatus.DELIVERED,
                        dm_id=result.dm_id,
                        error_message=None,
                        next_retry_at=None,
                        updated_at=now,
                    )
                )
                self.db.commit()
                self.stats_service.decrement_queued()
                self.stats_service.increment_sent()
                logger.info(
                    "dm_job_delivered",
                    job_id=str(uid),
                    dm_id=result.dm_id,
                    user_id=job.user_id,
                )

        elif result.rate_limited or result.server_error:
            next_retry = _compute_next_retry(job.attempt_count)
            self.db.execute(
                update(DmJob)
                .where(DmJob.id == uid)
                .values(
                    status=DmJobStatus.QUEUED,
                    next_retry_at=next_retry,
                    error_message=result.error_message,
                    updated_at=now,
                )
            )
            self.db.commit()
            # Do NOT increment_queued() here; it's already counted in stats since it hasn't reached a terminal state.
            logger.warning(
                "dm_job_retry_scheduled",
                job_id=str(uid),
                reason=result.error_message,
                next_retry_at=next_retry.isoformat(),
                attempt=job.attempt_count,
            )

        elif result.permanent_failure:
            self.db.execute(
                update(DmJob)
                .where(DmJob.id == uid)
                .values(
                    status=DmJobStatus.FAILED,
                    error_message=result.error_message,
                    next_retry_at=None,
                    updated_at=now,
                )
            )
            self.db.commit()
            self.stats_service.decrement_queued()
            self.stats_service.increment_failed()
            logger.error(
                "dm_job_permanent_failure",
                job_id=str(uid),
                error=result.error_message,
            )

    def reconcile_pending_deliveries(self) -> None:
        """Poll the Pseudogram API for the delivery status of jobs in SENDING status."""
        use_pseudogram = bool(settings.pseudogram_api_key)
        if not use_pseudogram:
            return

        # Find jobs in SENDING status with a valid dm_id
        jobs = self.db.execute(
            select(DmJob).where(
                DmJob.status == DmJobStatus.SENDING,
                DmJob.dm_id.isnot(None),
            )
        ).scalars().all()

        if not jobs:
            return

        now = datetime.now(timezone.utc)
        for job in jobs:
            try:
                status_result = self.pseudogram_client.get_dm_status(job.dm_id)
                if status_result.delivered:
                    # Update status to delivered, decrement queued and increment sent
                    self.db.execute(
                        update(DmJob)
                        .where(DmJob.id == job.id)
                        .values(
                            status=DmJobStatus.DELIVERED,
                            error_message=None,
                            updated_at=now,
                        )
                    )
                    self.db.commit()
                    self.stats_service.decrement_queued()
                    self.stats_service.increment_sent()
                    logger.info("reconcile_delivery_success", job_id=str(job.id), dm_id=job.dm_id)

                elif status_result.failed:
                    # Delivery failed later. We must retry or mark failed permanently.
                    # Increment attempt count
                    new_attempt_count = job.attempt_count + 1
                    if new_attempt_count < settings.max_retry_attempts:
                        next_retry = _compute_next_retry(new_attempt_count)
                        self.db.execute(
                            update(DmJob)
                            .where(DmJob.id == job.id)
                            .values(
                                status=DmJobStatus.QUEUED,
                                attempt_count=new_attempt_count,
                                next_retry_at=next_retry,
                                error_message=status_result.error_message or "Delivery failed post-acceptance",
                                updated_at=now,
                            )
                        )
                        self.db.commit()
                        logger.warning(
                            "reconcile_delivery_failed_retry_scheduled",
                            job_id=str(job.id),
                            dm_id=job.dm_id,
                            attempt=new_attempt_count,
                        )
                    else:
                        self.db.execute(
                            update(DmJob)
                            .where(DmJob.id == job.id)
                            .values(
                                status=DmJobStatus.FAILED,
                                attempt_count=new_attempt_count,
                                error_message=status_result.error_message or "Max retry attempts exceeded after delivery failure",
                                updated_at=now,
                            )
                        )
                        self.db.commit()
                        self.stats_service.decrement_queued()
                        self.stats_service.increment_failed()
                        logger.error("reconcile_delivery_failed_permanently", job_id=str(job.id), dm_id=job.dm_id)

                else:
                    # Pending or queued: keep waiting
                    pass

            except Exception as exc:
                logger.error("reconcile_delivery_error", job_id=str(job.id), dm_id=job.dm_id, error=str(exc))

    def retry_pending_jobs(self) -> None:
        """
        Celery Beat task: find jobs due for retry and dispatch them.

        FIX Bug 3 / Bug 12: use an atomic UPDATE to claim jobs before
        dispatching, so multiple concurrent Beat instances (or overlapping
        ticks) cannot dispatch the same job twice.

        We do this by resetting `next_retry_at = NULL` atomically while
        also requiring `next_retry_at <= now`.  A second concurrent call
        sees `next_retry_at IS NULL` and skips those rows.
        """
        now = datetime.now(timezone.utc)

        # Atomic claim: set next_retry_at = NULL to prevent double-dispatch.
        claim_stmt = (
            update(DmJob)
            .where(
                DmJob.status == DmJobStatus.QUEUED,
                DmJob.next_retry_at.isnot(None),
                DmJob.next_retry_at <= now,
                DmJob.attempt_count < settings.max_retry_attempts,
            )
            .values(next_retry_at=None)
            .returning(DmJob.id)
            .execution_options(synchronize_session="fetch")
        )
        result = self.db.execute(claim_stmt)
        self.db.commit()

        job_ids = [row[0] for row in result.fetchall()]

        if not job_ids:
            return

        from app.workers.tasks import send_dm_task
        for job_id in job_ids:
            send_dm_task.delay(str(job_id))
            logger.info("dm_job_retry_dispatched", job_id=str(job_id))
