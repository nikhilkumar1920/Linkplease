"""
Stats service — all counters use atomic SQL UPDATE expressions to avoid
the read-modify-write race condition where two concurrent workers both
read the same value, increment in Python, and write the same result
(net effect: one increment is silently lost).

FIX Bug 5: Use `stats.sent = Stats.sent + 1` (SQL-level expression)
instead of `stats.sent += 1` (Python-level arithmetic on a cached value).
"""
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from sqlalchemy import select, update, case
from app.models.stats import Stats
from app.core.logging import get_logger

logger = get_logger(__name__)

STATS_ROW_ID = 1  # Single-row aggregate stats table


# ── Async (FastAPI) ────────────────────────────────────────────────────────

class StatsService:
    """Async stats service for FastAPI routes."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_stats(self) -> Stats:
        """Return the current stats row, creating it if absent."""
        result = await self.db.execute(select(Stats).where(Stats.id == STATS_ROW_ID))
        stats = result.scalar_one_or_none()
        if not stats:
            stats = Stats(id=STATS_ROW_ID, sent=0, failed=0, queued=0, duplicates_blocked=0)
            self.db.add(stats)
            await self.db.flush()
        return stats

    async def increment_sent(self) -> None:
        await self.db.execute(
            update(Stats)
            .where(Stats.id == STATS_ROW_ID)
            .values(sent=Stats.sent + 1)
        )

    async def increment_failed(self) -> None:
        await self.db.execute(
            update(Stats)
            .where(Stats.id == STATS_ROW_ID)
            .values(failed=Stats.failed + 1)
        )

    async def increment_queued(self, count: int = 1) -> None:
        await self.db.execute(
            update(Stats)
            .where(Stats.id == STATS_ROW_ID)
            .values(queued=Stats.queued + count)
        )

    async def decrement_queued(self, count: int = 1) -> None:
        # Guard against going negative with case expression
        await self.db.execute(
            update(Stats)
            .where(Stats.id == STATS_ROW_ID)
            .values(queued=case((Stats.queued < count, 0), else_=Stats.queued - count))
        )

    async def increment_duplicates_blocked(self) -> None:
        await self.db.execute(
            update(Stats)
            .where(Stats.id == STATS_ROW_ID)
            .values(duplicates_blocked=Stats.duplicates_blocked + 1)
        )


# ── Sync (Celery workers) ──────────────────────────────────────────────────

class SyncStatsService:
    """Synchronous stats service for Celery workers."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_stats(self) -> Stats:
        result = self.db.execute(select(Stats).where(Stats.id == STATS_ROW_ID))
        stats = result.scalar_one_or_none()
        if not stats:
            stats = Stats(id=STATS_ROW_ID, sent=0, failed=0, queued=0, duplicates_blocked=0)
            self.db.add(stats)
            self.db.flush()
        return stats

    def increment_sent(self) -> None:
        self.db.execute(
            update(Stats)
            .where(Stats.id == STATS_ROW_ID)
            .values(sent=Stats.sent + 1)
        )

    def increment_failed(self) -> None:
        self.db.execute(
            update(Stats)
            .where(Stats.id == STATS_ROW_ID)
            .values(failed=Stats.failed + 1)
        )

    def increment_queued(self, count: int = 1) -> None:
        self.db.execute(
            update(Stats)
            .where(Stats.id == STATS_ROW_ID)
            .values(queued=Stats.queued + count)
        )

    def decrement_queued(self, count: int = 1) -> None:
        self.db.execute(
            update(Stats)
            .where(Stats.id == STATS_ROW_ID)
            .values(queued=case((Stats.queued < count, 0), else_=Stats.queued - count))
        )

    def increment_duplicates_blocked(self) -> None:
        self.db.execute(
            update(Stats)
            .where(Stats.id == STATS_ROW_ID)
            .values(duplicates_blocked=Stats.duplicates_blocked + 1)
        )
