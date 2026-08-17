import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, func, UniqueConstraint, JSON, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.db.types import GUID


class ProcessedEvent(Base):
    __tablename__ = "processed_events"

    __table_args__ = (
        UniqueConstraint("event_id", name="uq_processed_events_event_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        primary_key=True,
        default=uuid.uuid4,
    )
    event_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
        index=True,
    )
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    payload: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )

    def __repr__(self) -> str:
        return f"<ProcessedEvent id={self.id} event_id={self.event_id!r}>"
