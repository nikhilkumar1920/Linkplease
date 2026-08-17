import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import String, DateTime, Integer, Text, func, UniqueConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.db.types import GUID


class DmJobStatus:
    QUEUED = "queued"
    SENDING = "sending"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"

    ALL = [QUEUED, SENDING, DELIVERED, FAILED, CANCELLED]


class DmJob(Base):
    __tablename__ = "dm_jobs"

    __table_args__ = (
        # Prevent sending the same rule DM to the same user twice
        UniqueConstraint("user_id", "rule_id", name="uq_dm_jobs_user_rule"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    rule_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("rules.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )
    # event_id from the webhook (for dedup / comment.deleted matching)
    event_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )
    # comment_id from data.comment_id — used when calling POST /v1/dm/send
    # and for matching comment.deleted events
    comment_id: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DmJobStatus.QUEUED,
        index=True,
    )
    dm_id: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )
    error_message: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<DmJob id={self.id} user_id={self.user_id!r} "
            f"rule_id={self.rule_id} status={self.status!r}>"
        )
