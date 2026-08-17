import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import String, Boolean, DateTime, func, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base
from app.db.types import GUID


class Rule(Base):
    __tablename__ = "rules"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    instagram_account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        GUID(),
        ForeignKey("instagram_accounts.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    keyword: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )
    dm_message: Mapped[str] = mapped_column(
        String(2000),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    instagram_account = relationship("InstagramAccount", back_populates="rules")

    def __repr__(self) -> str:
        return f"<Rule id={self.id} keyword={self.keyword!r}>"
