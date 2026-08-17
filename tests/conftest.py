"""
Shared pytest fixtures for all tests.

Uses in-memory SQLite so tests run without PostgreSQL or asyncpg installed.
The key insight: in-memory SQLite uses a SINGLE shared connection via StaticPool
so all DB operations (setup + FastAPI request handler) see the same tables/data.
"""
import asyncio
import hashlib
import hmac
import os
from typing import AsyncGenerator, Generator
from unittest.mock import MagicMock

# ── Set test DB URLs BEFORE importing anything from app ─────────────────────
# The lazy engine in db/session.py reads settings at first use.
# By patching env vars here (before any import), we ensure the lazy engine
# uses SQLite, not PostgreSQL.
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["DATABASE_URL_SYNC"] = "sqlite:///:memory:"
os.environ.setdefault("WEBHOOK_SECRET", "test-webhook-secret")
os.environ.setdefault("PSEUDOGRAM_API_URL", "http://pseudogram-test")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DEBUG", "false")

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    create_async_engine,
    async_sessionmaker,
)
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

# Now safe to import app modules
from app.db.base import Base
from app.db import all_models  # noqa: F401 — registers all models
from app.main import app
from app.core.config import settings


# ---------------------------------------------------------------------------
# Shared SQLite connection strings with a name so StaticPool shares them
# ---------------------------------------------------------------------------
# Using a named file-like URL for in-memory SQLite so that async and sync
# engines can share the same database within a test.
SQLITE_ASYNC_URL = "sqlite+aiosqlite:///file:testdb?mode=memory&cache=shared&uri=true"
SQLITE_SYNC_URL = "sqlite:///file:testdb?mode=memory&cache=shared&uri=true"


@pytest.fixture(scope="session")
def event_loop():
    """Single event loop for the whole test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="function")
async def async_engine():
    """
    Fresh async SQLite engine per test.
    Uses a named in-memory DB so the async engine and any sync access
    share the same connection.
    """
    engine = create_async_engine(
        SQLITE_ASYNC_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def async_session(async_engine) -> AsyncGenerator[AsyncSession, None]:
    """Async DB session backed by the test SQLite engine."""
    factory = async_sessionmaker(
        bind=async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )
    async with factory() as session:
        yield session


@pytest.fixture(scope="function")
def sync_engine():
    """Fresh sync SQLite engine per test with all tables created."""
    engine = create_engine(
        SQLITE_SYNC_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    # Seed the stats row so workers can increment counters
    from sqlalchemy.orm import Session as SyncSession
    from app.models.stats import Stats
    with SyncSession(engine) as s:
        if not s.get(Stats, 1):
            s.add(Stats(id=1, sent=0, failed=0, queued=0, duplicates_blocked=0))
            s.commit()
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture(scope="function")
def sync_session(sync_engine) -> Generator[Session, None, None]:
    """Sync DB session backed by the test SQLite engine (for Celery worker tests)."""
    factory = sessionmaker(bind=sync_engine, autoflush=False, autocommit=False)
    session = factory()
    yield session
    session.close()


# ---------------------------------------------------------------------------
# FastAPI test client — injects the TEST engine's session into every request
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture(scope="function")
async def test_client(async_engine) -> AsyncGenerator[AsyncClient, None]:
    """
    Async HTTP client for the FastAPI app.

    Overrides the DB dependency to use a fresh session from the TEST engine
    for every request, so tables exist and data is visible.
    Also seeds the stats row.
    """
    # Build a session factory from the TEST engine
    test_factory = async_sessionmaker(
        bind=async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )

    # Seed stats row
    async with test_factory() as seed_session:
        from app.models.stats import Stats
        from sqlalchemy import select
        result = await seed_session.execute(select(Stats).where(Stats.id == 1))
        if result.scalar_one_or_none() is None:
            seed_session.add(Stats(id=1, sent=0, failed=0, queued=0, duplicates_blocked=0))
            await seed_session.commit()

    async def override_get_db():
        """Each request gets its own session from the TEST engine."""
        async with test_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    # The routes use get_db (from api/deps.py) as the dependency, not get_async_session
    from app.api.deps import get_db
    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# HMAC signing helper
# ---------------------------------------------------------------------------

@pytest.fixture
def sign_payload():
    """Return a callable that signs a raw bytes payload with the test secret."""
    def _sign(body: bytes) -> str:
        digest = hmac.new(
            key=settings.webhook_secret.encode("utf-8"),
            msg=body,
            digestmod=hashlib.sha256,
        ).hexdigest()
        return f"sha256={digest}"
    return _sign


# ---------------------------------------------------------------------------
# Pseudogram mock client fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_pseudogram_success():
    """PseudogramClient mock returning 202 success."""
    from app.utils.pseudogram_client import DmSendResult, DmStatusResult
    mock = MagicMock()
    mock.send_dm.return_value = DmSendResult(success=True, dm_id="dm-test-123")
    mock.get_dm_status.return_value = DmStatusResult(delivered=True)
    return mock


@pytest.fixture
def mock_pseudogram_rate_limited():
    """PseudogramClient mock returning 429."""
    from app.utils.pseudogram_client import DmSendResult
    mock = MagicMock()
    mock.send_dm.return_value = DmSendResult(
        rate_limited=True, error_message="Rate limited"
    )
    return mock


@pytest.fixture
def mock_pseudogram_failure():
    """PseudogramClient mock returning 400 permanent failure."""
    from app.utils.pseudogram_client import DmSendResult
    mock = MagicMock()
    mock.send_dm.return_value = DmSendResult(
        permanent_failure=True, error_message="Bad request"
    )
    return mock
