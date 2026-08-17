"""
Entry point for running the Celery worker.

Usage:
    celery -A celery_worker.celery_app worker --loglevel=info
    celery -A celery_worker.celery_app beat --loglevel=info
"""
from app.workers.celery_app import celery_app  # noqa: F401

if __name__ == "__main__":
    celery_app.start()
