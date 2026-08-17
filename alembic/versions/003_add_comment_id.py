"""Add comment_id to dm_jobs

Revision ID: 003
Revises: 002
Create Date: 2026-08-16 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("dm_jobs", sa.Column("comment_id", sa.String(255), nullable=True))
    op.create_index("ix_dm_jobs_comment_id", "dm_jobs", ["comment_id"])


def downgrade() -> None:
    op.drop_index("ix_dm_jobs_comment_id", table_name="dm_jobs")
    op.drop_column("dm_jobs", "comment_id")
