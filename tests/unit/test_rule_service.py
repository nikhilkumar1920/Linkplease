"""Unit tests for the RuleService."""
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.rule import Rule
from app.schemas.rule import RuleCreate
from app.services.rule_service import RuleService


@pytest.mark.asyncio
class TestRuleService:
    async def test_create_rule(self, async_session: AsyncSession):
        service = RuleService(async_session)
        payload = RuleCreate(keyword="PRICE", dm_message="Here is the price list")
        rule = await service.create_rule(payload)

        assert rule.id is not None
        assert rule.keyword == "PRICE"
        assert rule.dm_message == "Here is the price list"
        assert rule.is_active is True

    async def test_get_rule_by_id(self, async_session: AsyncSession):
        service = RuleService(async_session)
        rule = await service.create_rule(
            RuleCreate(keyword="SALE", dm_message="Sale details")
        )
        await async_session.commit()

        fetched = await service.get_rule(str(rule.id))
        assert fetched is not None
        assert fetched.id == rule.id

    async def test_get_rule_invalid_uuid(self, async_session: AsyncSession):
        service = RuleService(async_session)
        result = await service.get_rule("not-a-uuid")
        assert result is None

    async def test_get_rule_not_found(self, async_session: AsyncSession):
        service = RuleService(async_session)
        import uuid
        result = await service.get_rule(str(uuid.uuid4()))
        assert result is None

    async def test_list_active_rules_empty(self, async_session: AsyncSession):
        service = RuleService(async_session)
        rules = await service.list_active_rules()
        assert rules == []

    async def test_list_active_rules_returns_active_only(self, async_session: AsyncSession):
        service = RuleService(async_session)
        # Create two active rules
        r1 = await service.create_rule(RuleCreate(keyword="A", dm_message="msg A"))
        r2 = await service.create_rule(RuleCreate(keyword="B", dm_message="msg B"))
        await async_session.commit()

        # Deactivate r2
        await service.deactivate_rule(str(r2.id))
        await async_session.commit()

        active = await service.list_active_rules()
        ids = [r.id for r in active]
        assert r1.id in ids
        assert r2.id not in ids

    async def test_deactivate_rule(self, async_session: AsyncSession):
        service = RuleService(async_session)
        rule = await service.create_rule(RuleCreate(keyword="X", dm_message="msg"))
        await async_session.commit()

        result = await service.deactivate_rule(str(rule.id))
        assert result is True

        updated = await service.get_rule(str(rule.id))
        assert updated.is_active is False

    async def test_deactivate_nonexistent_rule(self, async_session: AsyncSession):
        service = RuleService(async_session)
        import uuid
        result = await service.deactivate_rule(str(uuid.uuid4()))
        assert result is False

    async def test_find_matching_rules_case_insensitive(self, async_session: AsyncSession):
        service = RuleService(async_session)
        await service.create_rule(RuleCreate(keyword="PRICE", dm_message="price info"))
        await async_session.commit()

        matches = await service.find_matching_rules("What is the price for this?")
        assert len(matches) == 1
        assert matches[0].keyword == "PRICE"

    async def test_find_matching_rules_no_match(self, async_session: AsyncSession):
        service = RuleService(async_session)
        await service.create_rule(RuleCreate(keyword="SALE", dm_message="sale info"))
        await async_session.commit()

        matches = await service.find_matching_rules("What time does the store open?")
        assert len(matches) == 0

    async def test_find_matching_rules_multiple_keywords(self, async_session: AsyncSession):
        service = RuleService(async_session)
        await service.create_rule(RuleCreate(keyword="PRICE", dm_message="price info"))
        await service.create_rule(RuleCreate(keyword="SALE", dm_message="sale info"))
        await async_session.commit()

        # Comment contains both keywords
        matches = await service.find_matching_rules("What is the price during the sale?")
        assert len(matches) == 2

    async def test_find_matching_rules_ignores_inactive(self, async_session: AsyncSession):
        service = RuleService(async_session)
        rule = await service.create_rule(RuleCreate(keyword="DISCOUNT", dm_message="info"))
        await async_session.commit()
        await service.deactivate_rule(str(rule.id))
        await async_session.commit()

        matches = await service.find_matching_rules("Get a big discount today!")
        assert len(matches) == 0

    async def test_find_matching_rules_partial_match(self, async_session: AsyncSession):
        """Keyword should match anywhere in the text."""
        service = RuleService(async_session)
        await service.create_rule(RuleCreate(keyword="PROMO", dm_message="promo info"))
        await async_session.commit()

        matches = await service.find_matching_rules("Use code PROMO2024 for 20% off!")
        assert len(matches) == 1
