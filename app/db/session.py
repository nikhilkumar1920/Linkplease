from typing import AsyncGenerator, Optional
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
    AsyncEngine,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.engine import Engine
from app.core.config import settings

# ---------------------------------------------------------------------------
# Lazy engine singletons — created on first use so the module can be imported
# without asyncpg/psycopg2 being installed (e.g. during tests that override
# the DB URL before the engine is built).
# ---------------------------------------------------------------------------

_async_engine: Optional[AsyncEngine] = None
_sync_engine: Optional[Engine] = None
_AsyncSessionLocal: Optional[async_sessionmaker] = None
_SyncSessionLocal: Optional[sessionmaker] = None


def _get_async_engine() -> AsyncEngine:
    global _async_engine
    if _async_engine is None:
        url = settings.database_url
        # SQLite doesn't support pool_size / max_overflow
        is_sqlite = url.startswith("sqlite")
        kwargs: dict = dict(echo=settings.debug, pool_pre_ping=not is_sqlite)
        if not is_sqlite:
            kwargs.update(pool_size=10, max_overflow=20)
        _async_engine = create_async_engine(url, **kwargs)
    return _async_engine


def _get_sync_engine() -> Engine:
    global _sync_engine
    if _sync_engine is None:
        url = settings.database_url_sync
        is_sqlite = url.startswith("sqlite")
        kwargs: dict = dict(echo=settings.debug, pool_pre_ping=not is_sqlite)
        if not is_sqlite:
            kwargs.update(pool_size=10, max_overflow=20)
        if is_sqlite:
            kwargs["connect_args"] = {"check_same_thread": False}
        _sync_engine = create_engine(url, **kwargs)
    return _sync_engine


def _get_async_session_factory() -> async_sessionmaker:
    global _AsyncSessionLocal
    if _AsyncSessionLocal is None:
        _AsyncSessionLocal = async_sessionmaker(
            bind=_get_async_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
            autocommit=False,
        )
    return _AsyncSessionLocal


def _get_sync_session_factory() -> sessionmaker:
    global _SyncSessionLocal
    if _SyncSessionLocal is None:
        _SyncSessionLocal = sessionmaker(
            bind=_get_sync_engine(),
            autoflush=False,
            autocommit=False,
        )
    return _SyncSessionLocal


def reset_engines() -> None:
    """Reset cached engines and session factories (used in tests)."""
    global _async_engine, _sync_engine, _AsyncSessionLocal, _SyncSessionLocal
    _async_engine = None
    _sync_engine = None
    _AsyncSessionLocal = None
    _SyncSessionLocal = None


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency for FastAPI route handlers."""
    factory = _get_async_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_sync_session() -> Session:
    """Return a new sync session for Celery tasks."""
    return _get_sync_session_factory()()
