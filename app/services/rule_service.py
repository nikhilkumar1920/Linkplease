import uuid
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.rule import Rule
from app.schemas.rule import RuleCreate
from app.core.logging import get_logger

logger = get_logger(__name__)


class RuleService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_rule(self, payload: RuleCreate) -> Rule:
        """Create a new keyword DM rule."""
        rule = Rule(
            keyword=payload.keyword,
            dm_message=payload.dm_message,
            is_active=True,
            instagram_account_id=payload.instagram_account_id,
        )
        self.db.add(rule)
        await self.db.flush()
        await self.db.refresh(rule)
        logger.info("rule_created", rule_id=str(rule.id), keyword=rule.keyword, instagram_account_id=str(rule.instagram_account_id))
        return rule

    async def get_rule(self, rule_id: str) -> Optional[Rule]:
        """Fetch a rule by ID."""
        try:
            uid = uuid.UUID(rule_id)
        except ValueError:
            return None
        result = await self.db.execute(select(Rule).where(Rule.id == uid))
        return result.scalar_one_or_none()

    async def list_active_rules(self, instagram_account_id: Optional[str] = None) -> list[Rule]:
        """Return all active rules, optionally filtered by instagram_account_id."""
        stmt = select(Rule).where(Rule.is_active.is_(True))
        if instagram_account_id:
            try:
                stmt = stmt.where(Rule.instagram_account_id == uuid.UUID(instagram_account_id))
            except ValueError:
                pass
        result = await self.db.execute(stmt.order_by(Rule.created_at.desc()))
        return list(result.scalars().all())

    async def deactivate_rule(self, rule_id: str) -> bool:
        """Soft-delete a rule by marking it inactive."""
        rule = await self.get_rule(rule_id)
        if not rule:
            return False
        rule.is_active = False
        await self.db.flush()
        logger.info("rule_deactivated", rule_id=rule_id)
        return True

    async def find_matching_rules(self, comment_text: str, instagram_business_id: Optional[str] = None) -> list[Rule]:
        """
        Return all active rules whose keyword appears in the comment text
        (case-insensitive substring match), optionally filtered by connected Instagram Business ID.
        """
        stmt = select(Rule).where(Rule.is_active.is_(True))
        
        if instagram_business_id:
            from app.models.instagram_account import InstagramAccount
            acc_result = await self.db.execute(
                select(InstagramAccount).where(InstagramAccount.instagram_business_id == instagram_business_id)
            )
            account = acc_result.scalar_one_or_none()
            if account:
                stmt = stmt.where(Rule.instagram_account_id == account.id)
            else:
                return []

        result = await self.db.execute(stmt)
        all_rules = result.scalars().all()
        text_lower = comment_text.lower()
        return [r for r in all_rules if r.keyword.lower() in text_lower]
