import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base
from app.db.types import GUID


class InstagramAccount(Base):
    __tablename__ = "instagram_accounts"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    instagram_business_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
        index=True,
    )
    username: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    page_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    page_access_token: Mapped[str] = mapped_column(
        String(2048),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationship to user's configured rules
    rules = relationship("Rule", back_populates="instagram_account", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<InstagramAccount id={self.id} username={self.username!r}>"
