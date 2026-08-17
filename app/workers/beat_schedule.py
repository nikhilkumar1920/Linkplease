from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    # Poll for DM jobs due for retry every 5 seconds
    "retry-pending-dm-jobs": {
        "task": "app.workers.tasks.retry_pending_jobs_task",
        "schedule": 5.0,  # every 5 seconds
        "options": {"expires": 4},  # drop if not picked up within 4s
    },
    # Reconcile delivery status every 5 seconds
    "reconcile-dm-deliveries": {
        "task": "app.workers.tasks.reconcile_deliveries_task",
        "schedule": 5.0,  # every 5 seconds
        "options": {"expires": 4},
    },
}
