from datetime import datetime
from sqlalchemy import Integer, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class Stats(Base):
    __tablename__ = "stats"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )
    sent: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    failed: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    queued: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    duplicates_blocked: Mapped[int] = mapped_column(
        Integer,
        default=0,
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
            f"<Stats sent={self.sent} failed={self.failed} "
            f"queued={self.queued} duplicates_blocked={self.duplicates_blocked}>"
        )
