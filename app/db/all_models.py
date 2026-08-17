"""
Import all models in one place so that Alembic autogenerate can discover them
and so SQLAlchemy metadata is fully populated before create_all() is called.
"""
from app.models.rule import Rule  # noqa: F401
from app.models.processed_event import ProcessedEvent  # noqa: F401
from app.models.dm_job import DmJob  # noqa: F401
from app.models.stats import Stats  # noqa: F401
from app.db.base import Base  # noqa: F401

__all__ = ["Base", "Rule", "ProcessedEvent", "DmJob", "Stats"]
