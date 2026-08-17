"""Integration tests for the /stats endpoint."""
import json
import hashlib
import hmac
from unittest.mock import patch, MagicMock

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.stats import Stats
from app.services.stats_service import StatsService


def _make_signature(body: bytes) -> str:
    digest = hmac.new(
        key=settings.webhook_secret.encode("utf-8"),
        msg=body,
        digestmod=hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def _signed_headers(body: bytes, header: str = "X-Signature") -> dict:
    return {
        "Content-Type": "application/json",
        header: _make_signature(body),
    }


@pytest.mark.asyncio
class TestStatsEndpoint:
    async def test_get_stats_default_zeros(self, test_client: AsyncClient):
        """Stats should return zeros when no activity has occurred."""
        response = await test_client.get("/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["sent"] == 0
        assert data["failed"] == 0
        assert data["queued"] == 0
        assert data["duplicates_blocked"] == 0

    async def test_stats_increments_after_webhook(
        self,
        test_client: AsyncClient,
        async_session: AsyncSession,
    ):
        """After creating a rule and receiving a matching webhook, queued increases."""
        # Create a rule
        create_resp = await test_client.post(
            "/rules",
            json={"keyword": "PRICE", "dm_message": "Price list"},
        )
        assert create_resp.status_code == 201

        # Flat payload — normalised by WebhookPayload.from_raw
        payload = {
            "event_id": "stats-test-evt-001",
            "event_type": "comment.created",
            "comment_text": "What is the PRICE?",
            "user_id": "user-stats-1",
            "post_id": "post-1",
        }
        body = json.dumps(payload).encode()

        with patch("app.workers.tasks.send_dm_task") as mock_task:
            mock_task.delay = MagicMock()
            resp = await test_client.post(
                "/webhook",
                content=body,
                headers=_signed_headers(body),
            )
        assert resp.status_code == 200

        stats_resp = await test_client.get("/stats")
        assert stats_resp.status_code == 200
        data = stats_resp.json()
        assert data["queued"] >= 1

    async def test_stats_counts_duplicates_blocked(self, test_client: AsyncClient):
        """Sending the same event_id twice increments duplicates_blocked."""
        payload = {
            "event_id": "dup-stats-evt-001",
            "event_type": "comment.created",
            "comment_text": "Some text",
            "user_id": "user-99",
            "post_id": "post-99",
        }
        body = json.dumps(payload).encode()
        headers = _signed_headers(body)

        with patch("app.workers.tasks.send_dm_task") as mock_task:
            mock_task.delay = MagicMock()
            await test_client.post("/webhook", content=body, headers=headers)
            await test_client.post("/webhook", content=body, headers=headers)

        stats_resp = await test_client.get("/stats")
        data = stats_resp.json()
        assert data["duplicates_blocked"] >= 1

    async def test_stats_response_schema(self, test_client: AsyncClient):
        """Stats response must contain all required fields."""
        response = await test_client.get("/stats")
        assert response.status_code == 200
        data = response.json()
        required_fields = {"sent", "failed", "queued", "duplicates_blocked"}
        assert required_fields.issubset(data.keys())
        for field in required_fields:
            assert isinstance(data[field], int)
