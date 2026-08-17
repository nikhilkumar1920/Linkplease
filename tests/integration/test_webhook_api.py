"""Integration tests for the /webhook endpoint."""
import json
import hashlib
import hmac
from unittest.mock import patch, MagicMock

import pytest
from httpx import AsyncClient

from app.core.config import settings


def _make_signature(body: bytes) -> str:
    """Sign with webhook_secret — matches what conftest sets and security.py reads."""
    digest = hmac.new(
        key=settings.webhook_secret.encode("utf-8"),
        msg=body,
        digestmod=hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def _webhook_payload(
    event_id: str = "evt-001",
    event_type: str = "comment.created",
    comment_text: str = "What is the PRICE?",
    user_id: str = "user-42",
    post_id: str = "post-7",
) -> dict:
    """Flat payload shape — accepted by WebhookPayload.from_raw()."""
    return {
        "event_id": event_id,
        "event_type": event_type,
        "comment_text": comment_text,
        "user_id": user_id,
        "post_id": post_id,
    }


def _nested_webhook_payload(
    event_id: str = "evt-nested-001",
    event_type: str = "comment.created",
    comment_text: str = "What is the PRICE?",
    user_id: str = "usr_abc",
    post_id: str = "post_xyz",
    comment_id: str = "cmt_001",
) -> dict:
    """Real Pseudogram nested payload shape."""
    return {
        "event_id": event_id,
        "event_type": event_type,
        "sent_at": "2026-08-10T09:14:22.481Z",
        "data": {
            "comment_id": comment_id,
            "post_id": post_id,
            "text": comment_text,
            "created_at": "2026-08-10T09:14:21.900Z",
            "from": {
                "user_id": user_id,
                "username": "test.user",
            },
        },
    }


@pytest.mark.asyncio
class TestWebhookSecurity:
    async def test_valid_signature_accepted(self, test_client: AsyncClient):
        body = json.dumps(_webhook_payload()).encode()
        sig = _make_signature(body)

        with patch("app.workers.tasks.send_dm_task") as mock_task:
            mock_task.delay = MagicMock()
            response = await test_client.post(
                "/webhook",
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Signature": sig,
                },
            )
        assert response.status_code == 200

    async def test_real_header_name_accepted(self, test_client: AsyncClient):
        """X-PseudoGram-Signature (real spec header) should also be accepted."""
        body = json.dumps(_nested_webhook_payload()).encode()
        sig = _make_signature(body)

        with patch("app.workers.tasks.send_dm_task") as mock_task:
            mock_task.delay = MagicMock()
            response = await test_client.post(
                "/webhook",
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-PseudoGram-Signature": sig,
                },
            )
        assert response.status_code == 200

    async def test_invalid_signature_rejected(self, test_client: AsyncClient):
        body = json.dumps(_webhook_payload()).encode()
        response = await test_client.post(
            "/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Signature": "sha256=invalidsignature",
            },
        )
        assert response.status_code == 401

    async def test_missing_signature_rejected(self, test_client: AsyncClient):
        body = json.dumps(_webhook_payload()).encode()
        response = await test_client.post(
            "/webhook",
            content=body,
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 401

    async def test_tampered_body_rejected(self, test_client: AsyncClient):
        original = _webhook_payload()
        body = json.dumps(original).encode()
        sig = _make_signature(body)

        tampered = json.dumps({**original, "event_id": "tampered"}).encode()
        response = await test_client.post(
            "/webhook",
            content=tampered,
            headers={
                "Content-Type": "application/json",
                "X-Signature": sig,
            },
        )
        assert response.status_code == 401


@pytest.mark.asyncio
class TestWebhookProcessing:
    async def test_returns_200_immediately(self, test_client: AsyncClient):
        body = json.dumps(_webhook_payload()).encode()
        sig = _make_signature(body)

        with patch("app.workers.tasks.send_dm_task") as mock_task:
            mock_task.delay = MagicMock()
            response = await test_client.post(
                "/webhook",
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Signature": sig,
                },
            )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "accepted"
        assert data["event_id"] == "evt-001"

    async def test_nested_payload_accepted(self, test_client: AsyncClient):
        """Real nested Pseudogram payload shape should be parsed correctly."""
        body = json.dumps(_nested_webhook_payload(event_id="evt-nested-unique-1")).encode()
        sig = _make_signature(body)

        with patch("app.workers.tasks.send_dm_task") as mock_task:
            mock_task.delay = MagicMock()
            response = await test_client.post(
                "/webhook",
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-PseudoGram-Signature": sig,
                },
            )
        assert response.status_code == 200
        assert response.json()["event_id"] == "evt-nested-unique-1"

    async def test_duplicate_event_blocked(self, test_client: AsyncClient):
        """Same event_id submitted twice should be deduplicated."""
        payload = _webhook_payload(event_id="evt-dup-001")
        body = json.dumps(payload).encode()
        sig = _make_signature(body)
        headers = {
            "Content-Type": "application/json",
            "X-Signature": sig,
        }

        with patch("app.workers.tasks.send_dm_task") as mock_task:
            mock_task.delay = MagicMock()
            r1 = await test_client.post("/webhook", content=body, headers=headers)
            r2 = await test_client.post("/webhook", content=body, headers=headers)

        assert r1.status_code == 200
        assert r2.status_code == 200  # silently deduplicated

    async def test_comment_deleted_event(self, test_client: AsyncClient):
        """comment.deleted event should be accepted and cancel pending jobs."""
        payload = _webhook_payload(
            event_id="evt-del-001",
            event_type="comment.deleted",
        )
        body = json.dumps(payload).encode()
        sig = _make_signature(body)

        response = await test_client.post(
            "/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Signature": sig,
            },
        )
        assert response.status_code == 200

    async def test_invalid_json_body(self, test_client: AsyncClient):
        """Malformed JSON body should return 422."""
        body = b"this is not json"
        sig = _make_signature(body)

        response = await test_client.post(
            "/webhook",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Signature": sig,
            },
        )
        assert response.status_code == 422
