"""Add composite index for retry_pending_jobs atomic claim query

Revision ID: 002
Revises: 001
Create Date: 2024-01-02 00:00:00.000000

The retry_pending_jobs() UPDATE claims rows with:
  WHERE status = 'queued'
    AND next_retry_at IS NOT NULL
    AND next_retry_at <= now()
    AND attempt_count < max_retries

A partial composite index on (status, next_retry_at) makes this fast
even with millions of rows in dm_jobs.
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Composite partial index for the Beat retry-claim UPDATE
    op.create_index(
        "ix_dm_jobs_retry_claim",
        "dm_jobs",
        ["status", "next_retry_at"],
        postgresql_where=sa.text("status = 'queued' AND next_retry_at IS NOT NULL"),
    )

    # Composite index for the webhook service duplicate-check query
    op.create_index(
        "ix_dm_jobs_user_event",
        "dm_jobs",
        ["user_id", "event_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_dm_jobs_user_event", table_name="dm_jobs")
    op.drop_index("ix_dm_jobs_retry_claim", table_name="dm_jobs")
