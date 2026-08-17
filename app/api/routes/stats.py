from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_db
from app.schemas.stats import StatsResponse
from app.services.stats_service import StatsService

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get(
    "",
    response_model=StatsResponse,
    summary="Get DM delivery statistics",
)
async def get_stats(
    db: AsyncSession = Depends(get_db),
) -> StatsResponse:
    """
    Return aggregate DM delivery statistics:
    - sent: number of successfully delivered DMs
    - failed: number of permanently failed DMs
    - queued: number of DMs waiting or being retried
    - duplicates_blocked: number of duplicate events prevented
    """
    service = StatsService(db)
    stats = await service.get_stats()
    return StatsResponse(
        sent=stats.sent,
        failed=stats.failed,
        queued=stats.queued,
        duplicates_blocked=stats.duplicates_blocked,
    )
