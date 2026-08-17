from celery import Celery
from app.core.config import settings

celery_app = Celery(
    "dm_automation",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    # Serialization
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,

    # Task execution
    task_acks_late=True,                    # Ack only after successful processing
    task_reject_on_worker_lost=True,        # Re-queue if worker dies
    worker_prefetch_multiplier=1,           # Prevent task hoarding
    task_track_started=True,

    # Result backend
    result_expires=3600,                    # Keep results for 1 hour

    # Retry defaults
    task_max_retries=0,                     # We handle retries manually via beat
    task_default_retry_delay=60,

    # Beat schedule is imported from beat_schedule.py
)

# Load beat schedule
from app.workers.beat_schedule import CELERY_BEAT_SCHEDULE  # noqa: E402
celery_app.conf.beat_schedule = CELERY_BEAT_SCHEDULE
