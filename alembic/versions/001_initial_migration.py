"""Initial migration - create all tables

Revision ID: 001
Revises:
Create Date: 2024-01-01 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- rules table ---
    op.create_table(
        "rules",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("keyword", sa.String(255), nullable=False),
        sa.Column("dm_message", sa.String(2000), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_rules_id", "rules", ["id"])
    op.create_index("ix_rules_keyword", "rules", ["keyword"])
    op.create_index("ix_rules_is_active", "rules", ["is_active"])

    # --- processed_events table ---
    op.create_table(
        "processed_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("event_id", sa.String(255), nullable=False),
        sa.Column(
            "processed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.UniqueConstraint("event_id", name="uq_processed_events_event_id"),
    )
    op.create_index(
        "ix_processed_events_event_id", "processed_events", ["event_id"], unique=True
    )

    # --- dm_jobs table ---
    op.create_table(
        "dm_jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "rule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("rules.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("event_id", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("dm_id", sa.String(255), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("user_id", "rule_id", name="uq_dm_jobs_user_rule"),
    )
    op.create_index("ix_dm_jobs_id", "dm_jobs", ["id"])
    op.create_index("ix_dm_jobs_rule_id", "dm_jobs", ["rule_id"])
    op.create_index("ix_dm_jobs_user_id", "dm_jobs", ["user_id"])
    op.create_index("ix_dm_jobs_event_id", "dm_jobs", ["event_id"])
    op.create_index("ix_dm_jobs_status", "dm_jobs", ["status"])
    op.create_index("ix_dm_jobs_next_retry_at", "dm_jobs", ["next_retry_at"])

    # --- stats table ---
    op.create_table(
        "stats",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("sent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("queued", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "duplicates_blocked", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # Seed the single stats row
    op.execute("INSERT INTO stats (id, sent, failed, queued, duplicates_blocked) VALUES (1, 0, 0, 0, 0)")


def downgrade() -> None:
    op.drop_table("stats")
    op.drop_table("dm_jobs")
    op.drop_table("processed_events")
    op.drop_table("rules")
