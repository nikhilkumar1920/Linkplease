from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select, update, event as sa_event

from app.models.processed_event import ProcessedEvent
from app.models.dm_job import DmJob, DmJobStatus
from app.schemas.webhook import WebhookPayload
from app.services.rule_service import RuleService
from app.services.stats_service import StatsService
from app.core.logging import get_logger

logger = get_logger(__name__)


class WebhookService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def handle_webhook(self, payload: WebhookPayload) -> None:
        """
        Process an incoming webhook event.

        1. Deduplicate on event_id (unique DB constraint)
        2. comment.deleted  → cancel pending jobs for that comment_id
        3. comment.created  → match rules, create DM jobs, dispatch after commit
        """
        # ── 1. Deduplication ─────────────────────────────────────────────
        event_record = ProcessedEvent(
            event_id=payload.event_id,
            payload=payload.model_dump(),
        )
        self.db.add(event_record)
        try:
            await self.db.flush()
        except IntegrityError:
            await self.db.rollback()
            logger.warning("duplicate_event_blocked", event_id=payload.event_id)
            stats_service = StatsService(self.db)
            await stats_service.increment_duplicates_blocked()
            return

        # ── 2. comment.deleted ────────────────────────────────────────────
        if payload.event_type == "comment.deleted":
            await self._handle_comment_deleted(payload)
            return

        # ── 3. Ignore anything that isn't comment.created ─────────────────
        if payload.event_type != "comment.created":
            logger.info(
                "unhandled_event_type",
                event_type=payload.event_type,
                event_id=payload.event_id,
            )
            return

        # comment.created requires text and a user
        comment_text = payload.comment_text
        user_id = payload.user_id
        comment_id = payload.comment_id

        if not comment_text or not user_id:
            logger.info(
                "empty_comment_text_or_user",
                event_id=payload.event_id,
            )
            return

        # ── 4. Rule matching ──────────────────────────────────────────────
        rule_service = RuleService(self.db)
        matching_rules = await rule_service.find_matching_rules(comment_text, payload.instagram_business_id)

        if not matching_rules:
            logger.info(
                "no_matching_rules",
                event_id=payload.event_id,
                snippet=comment_text[:50],
            )
            return

        stats_service = StatsService(self.db)
        jobs_created = 0
        duplicates = 0

        for rule in matching_rules:
            # INSERT and let the DB's UNIQUE(user_id, rule_id) be the arbiter.
            # Catch IntegrityError per-rule so one duplicate doesn't block others.
            job = DmJob(
                rule_id=rule.id,
                user_id=user_id,
                event_id=payload.event_id,
                comment_id=comment_id,
                status=DmJobStatus.QUEUED,
            )
            self.db.add(job)
            try:
                await self.db.flush()
                jobs_created += 1
            except IntegrityError:
                await self.db.rollback()
                duplicates += 1
                logger.info(
                    "dm_job_duplicate_blocked",
                    user_id=user_id,
                    rule_id=str(rule.id),
                    event_id=payload.event_id,
                )
                await stats_service.increment_duplicates_blocked()

        # ── 5. Dispatch after commit (not before) ─────────────────────────
        if jobs_created > 0:
            result = await self.db.execute(
                select(DmJob).where(
                    DmJob.event_id == payload.event_id,
                    DmJob.user_id == user_id,
                    DmJob.status == DmJobStatus.QUEUED,
                )
            )
            new_jobs = result.scalars().all()
            job_ids = [str(j.id) for j in new_jobs]

            # Fire Celery tasks only after the DB transaction commits.
            @sa_event.listens_for(self.db.sync_session, "after_commit", once=True)
            def _dispatch_after_commit(session):  # noqa: ANN001
                from app.workers.tasks import send_dm_task
                for jid in job_ids:
                    send_dm_task.delay(jid)

            await stats_service.increment_queued(len(job_ids))

        logger.info(
            "webhook_processed",
            event_id=payload.event_id,
            jobs_created=jobs_created,
            duplicates_blocked=duplicates,
        )

    async def _handle_comment_deleted(self, payload: WebhookPayload) -> None:
        """
        Cancel queued/sending jobs for the deleted comment.

        The spec says only comment_id is populated in the data of a
        comment.deleted event, so we match on comment_id, not event_id.
        Atomic single UPDATE eliminates the race with in-flight workers.
        """
        comment_id = payload.comment_id

        stmt = (
            update(DmJob)
            .where(
                DmJob.comment_id == comment_id,
                DmJob.status.in_([DmJobStatus.QUEUED, DmJobStatus.SENDING]),
            )
            .values(status=DmJobStatus.CANCELLED)
            .execution_options(synchronize_session="fetch")
        )
        result = await self.db.execute(stmt)
        await self.db.flush()

        if result.rowcount > 0:
            stats_service = StatsService(self.db)
            await stats_service.decrement_queued(result.rowcount)

        logger.info(
            "comment_deleted_jobs_cancelled",
            comment_id=comment_id,
            cancelled_count=result.rowcount,
        )
