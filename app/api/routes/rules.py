from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_db
from app.schemas.rule import RuleCreate, RuleResponse
from app.services.rule_service import RuleService

router = APIRouter(prefix="/rules", tags=["rules"])


@router.post(
    "",
    response_model=RuleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new keyword DM rule",
)
async def create_rule(
    payload: RuleCreate,
    db: AsyncSession = Depends(get_db),
) -> RuleResponse:
    """
    Create a new rule that maps a keyword to a DM message.

    When a comment contains the keyword (case-insensitive), the specified
    DM will be automatically sent to the commenter.
    """
    service = RuleService(db)
    rule = await service.create_rule(payload)
    return RuleResponse(
        rule_id=rule.id,
        keyword=rule.keyword,
        dm_message=rule.dm_message,
    )


@router.get(
    "",
    response_model=list[RuleResponse],
    summary="List all active rules",
)
async def list_rules(
    instagram_account_id: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> list[RuleResponse]:
    """Return all active keyword DM rules, optionally filtered by Instagram account."""
    service = RuleService(db)
    rules = await service.list_active_rules(instagram_account_id=instagram_account_id)
    return [
        RuleResponse(
            rule_id=r.id,
            keyword=r.keyword,
            dm_message=r.dm_message,
        )
        for r in rules
    ]


@router.get(
    "/{rule_id}",
    response_model=RuleResponse,
    summary="Get a rule by ID",
)
async def get_rule(
    rule_id: str,
    db: AsyncSession = Depends(get_db),
) -> RuleResponse:
    """Fetch a single rule by its UUID."""
    service = RuleService(db)
    rule = await service.get_rule(rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")
    return RuleResponse(
        rule_id=rule.id,
        keyword=rule.keyword,
        dm_message=rule.dm_message,
    )


@router.delete(
    "/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deactivate a rule",
)
async def delete_rule(
    rule_id: str,
    db: AsyncSession = Depends(get_db),
) -> None:
    """Soft-delete (deactivate) a rule by its UUID."""
    service = RuleService(db)
    success = await service.deactivate_rule(rule_id)
    if not success:
        raise HTTPException(status_code=404, detail="Rule not found")
