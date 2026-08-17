"""Integration tests for the /rules API endpoints."""
import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestCreateRule:
    async def test_create_rule_success(self, test_client: AsyncClient):
        response = await test_client.post(
            "/rules",
            json={"keyword": "PRICE", "dm_message": "Here's the price list"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["keyword"] == "PRICE"
        assert data["dm_message"] == "Here's the price list"
        assert "rule_id" in data
        assert data["is_active"] is True

    async def test_create_rule_missing_keyword(self, test_client: AsyncClient):
        response = await test_client.post(
            "/rules",
            json={"dm_message": "Some message"},
        )
        assert response.status_code == 422

    async def test_create_rule_missing_dm_message(self, test_client: AsyncClient):
        response = await test_client.post(
            "/rules",
            json={"keyword": "PRICE"},
        )
        assert response.status_code == 422

    async def test_create_rule_empty_keyword(self, test_client: AsyncClient):
        response = await test_client.post(
            "/rules",
            json={"keyword": "   ", "dm_message": "Some message"},
        )
        assert response.status_code == 422

    async def test_create_rule_empty_dm_message(self, test_client: AsyncClient):
        response = await test_client.post(
            "/rules",
            json={"keyword": "PRICE", "dm_message": "   "},
        )
        assert response.status_code == 422


@pytest.mark.asyncio
class TestListRules:
    async def test_list_rules_empty(self, test_client: AsyncClient):
        response = await test_client.get("/rules")
        assert response.status_code == 200
        assert response.json() == []

    async def test_list_rules_returns_created(self, test_client: AsyncClient):
        await test_client.post(
            "/rules",
            json={"keyword": "SALE", "dm_message": "Sale details"},
        )
        response = await test_client.get("/rules")
        assert response.status_code == 200
        rules = response.json()
        assert len(rules) == 1
        assert rules[0]["keyword"] == "SALE"


@pytest.mark.asyncio
class TestGetRule:
    async def test_get_rule_by_id(self, test_client: AsyncClient):
        create_resp = await test_client.post(
            "/rules",
            json={"keyword": "PROMO", "dm_message": "Promo details"},
        )
        rule_id = create_resp.json()["rule_id"]

        response = await test_client.get(f"/rules/{rule_id}")
        assert response.status_code == 200
        assert response.json()["rule_id"] == rule_id

    async def test_get_rule_not_found(self, test_client: AsyncClient):
        import uuid
        response = await test_client.get(f"/rules/{uuid.uuid4()}")
        assert response.status_code == 404

    async def test_get_rule_invalid_id(self, test_client: AsyncClient):
        response = await test_client.get("/rules/not-a-uuid")
        assert response.status_code == 404


@pytest.mark.asyncio
class TestDeleteRule:
    async def test_deactivate_rule(self, test_client: AsyncClient):
        create_resp = await test_client.post(
            "/rules",
            json={"keyword": "DISCOUNT", "dm_message": "Discount info"},
        )
        rule_id = create_resp.json()["rule_id"]

        response = await test_client.delete(f"/rules/{rule_id}")
        assert response.status_code == 204

        # Rule should still exist but be inactive
        get_resp = await test_client.get(f"/rules/{rule_id}")
        assert get_resp.status_code == 200
        assert get_resp.json()["is_active"] is False

    async def test_deactivate_nonexistent_rule(self, test_client: AsyncClient):
        import uuid
        response = await test_client.delete(f"/rules/{uuid.uuid4()}")
        assert response.status_code == 404
