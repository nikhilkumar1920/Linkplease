from app.workers.celery_app import celery_app
from app.db.session import get_sync_session
from app.core.logging import get_logger

logger = get_logger(__name__)


@celery_app.task(
    name="app.workers.tasks.send_dm_task",
    bind=True,
    max_retries=0,              # Retries driven by beat polling, not Celery retries
    acks_late=True,
    # FIX: rate-limit to 10 DM sends per second per worker to avoid
    # overwhelming the Pseudogram API during backlog processing.
    rate_limit="10/s",
)
def send_dm_task(self, job_id: str) -> dict:
    """
    Celery task to send a DM for a given DmJob ID.

    Uses synchronous DB session since Celery workers run synchronously.
    Retry scheduling is persisted in dm_jobs.next_retry_at and polled by beat.
    The atomic status claim in DmService.process_job() guarantees that even
    if this task is dispatched twice for the same job_id, only one worker
    will successfully claim it.
    """
    logger.info("send_dm_task_started", job_id=job_id)

    db = get_sync_session()
    try:
        from app.services.dm_service import DmService
        service = DmService(db)
        service.process_job(job_id)
        return {"status": "processed", "job_id": job_id}
    except Exception as exc:
        logger.error("send_dm_task_error", job_id=job_id, error=str(exc))
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(
    name="app.workers.tasks.retry_pending_jobs_task",
    bind=True,
    max_retries=0,
    # Ensure only one instance runs at a time — if Beat fires before the
    # previous run finishes, the second is dropped (via expires in beat_schedule).
)
def retry_pending_jobs_task(self) -> dict:
    """
    Periodic task (run by Celery Beat) to find DM jobs due for retry
    and re-dispatch them. This makes retries survive worker restarts.
    """
    logger.info("retry_pending_jobs_task_started")

    db = get_sync_session()
    try:
        from app.services.dm_service import DmService
        service = DmService(db)
        service.retry_pending_jobs()
        return {"status": "ok"}
    except Exception as exc:
        logger.error("retry_pending_jobs_task_error", error=str(exc))
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(
    name="app.workers.tasks.reconcile_deliveries_task",
    bind=True,
    max_retries=0,
)
def reconcile_deliveries_task(self) -> dict:
    """
    Periodic task to reconcile in-flight DM deliveries by polling
    the Pseudogram API for status updates.
    """
    logger.info("reconcile_deliveries_task_started")

    db = get_sync_session()
    try:
        from app.services.dm_service import DmService
        service = DmService(db)
        service.reconcile_pending_deliveries()
        return {"status": "ok"}
    except Exception as exc:
        logger.error("reconcile_deliveries_task_error", error=str(exc))
        db.rollback()
        raise
    finally:
        db.close()
