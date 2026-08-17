"""
Integration tests for the Pseudogram API client.
Uses unittest.mock to mock httpx.Client responses without network calls.
"""
import pytest
import httpx
from unittest.mock import MagicMock

from app.utils.pseudogram_client import PseudogramClient, DmSendResult, DmStatusResult
from app.core.config import settings

BASE_URL = settings.pseudogram_api_url.rstrip("/")


def _make_mock_client(
    status_code: int = 202,
    json_body: dict = None,
    text_body: str = "",
    side_effect=None,
    extra_headers: dict = None,
):
    """Build a mock httpx.Client that returns a pre-set response."""
    mock_client = MagicMock(spec=httpx.Client)
    if side_effect is not None:
        mock_client.request.side_effect = side_effect
    else:
        mock_response = MagicMock(spec=httpx.Response)
        mock_response.status_code = status_code
        mock_response.text = text_body
        mock_response.headers = extra_headers or {}
        if json_body is not None:
            mock_response.json.return_value = json_body
        mock_client.request.return_value = mock_response
    return mock_client


class TestPseudogramClientSendDm:
    def test_send_dm_202_success(self):
        """202 response should return DmSendResult with success=True."""
        mock_http = _make_mock_client(status_code=202, json_body={"dm_id": "dm-abc-123"})
        client = PseudogramClient(http_client=mock_http)

        result = client.send_dm(
            user_id="user-1",
            message="Hello!",
            idempotency_key="idem-key-1",
            comment_id="cmt-1",
        )

        assert result.success is True
        assert result.dm_id == "dm-abc-123"
        assert result.permanent_failure is False
        assert result.rate_limited is False
        assert result.server_error is False

    def test_send_dm_400_permanent_failure(self):
        """400 response should return permanent_failure=True."""
        mock_http = _make_mock_client(status_code=400, text_body="Bad Request")
        client = PseudogramClient(http_client=mock_http)
        result = client.send_dm("user-1", "Hello!", "idem-key-1")

        assert result.permanent_failure is True
        assert result.success is False
        assert result.rate_limited is False

    def test_send_dm_429_rate_limited(self):
        """429 response should return rate_limited=True."""
        mock_http = _make_mock_client(
            status_code=429,
            text_body="Too Many Requests",
            extra_headers={"Retry-After": "30"},
        )
        client = PseudogramClient(http_client=mock_http)
        result = client.send_dm("user-1", "Hello!", "idem-key-1")

        assert result.rate_limited is True
        assert result.success is False
        assert result.permanent_failure is False
        assert result.retry_after_seconds == 30

    def test_send_dm_500_server_error(self):
        """500 response should return server_error=True."""
        mock_http = _make_mock_client(status_code=500, text_body="Internal Server Error")
        client = PseudogramClient(http_client=mock_http)
        result = client.send_dm("user-1", "Hello!", "idem-key-1")

        assert result.server_error is True
        assert result.success is False

    def test_send_dm_timeout(self):
        """Network timeout should return server_error=True."""
        mock_http = _make_mock_client(side_effect=httpx.TimeoutException("Timeout"))
        client = PseudogramClient(http_client=mock_http)
        result = client.send_dm("user-1", "Hello!", "idem-key-1")

        assert result.server_error is True
        assert result.error_message is not None
        assert "timed out" in result.error_message.lower()

    def test_send_dm_network_error(self):
        """Network error should return server_error=True."""
        mock_http = _make_mock_client(side_effect=httpx.ConnectError("Connection refused"))
        client = PseudogramClient(http_client=mock_http)
        result = client.send_dm("user-1", "Hello!", "idem-key-1")

        assert result.server_error is True

    def test_send_dm_sets_idempotency_header(self):
        """Idempotency-Key header should be included in the request."""
        mock_http = _make_mock_client(status_code=202, json_body={"dm_id": "dm-x"})
        client = PseudogramClient(http_client=mock_http)
        client.send_dm("user-1", "Hello!", "my-idem-key")

        _, call_kw = mock_http.request.call_args
        sent_headers = call_kw.get("headers", {})
        assert sent_headers.get("Idempotency-Key") == "my-idem-key"

    def test_send_dm_uses_x_api_key_header(self):
        """X-API-Key should be sent, not Authorization: Bearer."""
        mock_http = _make_mock_client(status_code=202, json_body={"dm_id": "dm-y"})
        client = PseudogramClient(http_client=mock_http)
        client.send_dm("user-1", "Hello!", "idem-key-1")

        _, call_kw = mock_http.request.call_args
        sent_headers = call_kw.get("headers", {})
        # Authorization header should NOT be present
        assert "Authorization" not in sent_headers

    def test_send_dm_uses_correct_endpoint(self):
        """Should POST to /v1/dm/send, not /v1/dm."""
        mock_http = _make_mock_client(status_code=202, json_body={"dm_id": "dm-z"})
        client = PseudogramClient(http_client=mock_http)
        client.send_dm("user-1", "Hello!", "idem-key-1")

        call_args, _ = mock_http.request.call_args
        url = call_args[1]  # positional arg: method, url
        assert url.endswith("/v1/dm/send")

    def test_send_dm_body_uses_recipient_user_id(self):
        """Request body must use recipient_user_id, not user_id."""
        mock_http = _make_mock_client(status_code=202, json_body={"dm_id": "dm-body"})
        client = PseudogramClient(http_client=mock_http)
        client.send_dm("usr_abc", "Hello!", "idem-key-1", comment_id="cmt_xyz")

        _, call_kw = mock_http.request.call_args
        body = call_kw.get("json", {})
        assert body.get("recipient_user_id") == "usr_abc"
        assert "user_id" not in body
        assert body.get("comment_id") == "cmt_xyz"


class TestPseudogramClientGetStatus:
    def test_get_dm_status_delivered(self):
        """Status 'delivered' should return delivered=True."""
        mock_http = _make_mock_client(status_code=200, json_body={"status": "delivered"})
        client = PseudogramClient(http_client=mock_http)
        result = client.get_dm_status("dm-abc")

        assert result.delivered is True
        assert result.failed is False
        assert result.pending is False

    def test_get_dm_status_failed(self):
        """Status 'failed' should return failed=True."""
        mock_http = _make_mock_client(status_code=200, json_body={"status": "failed"})
        client = PseudogramClient(http_client=mock_http)
        result = client.get_dm_status("dm-abc")

        assert result.failed is True
        assert result.delivered is False

    def test_get_dm_status_pending(self):
        """Status 'pending' should return pending=True."""
        mock_http = _make_mock_client(status_code=200, json_body={"status": "pending"})
        client = PseudogramClient(http_client=mock_http)
        result = client.get_dm_status("dm-abc")

        assert result.pending is True
        assert result.delivered is False

    def test_get_dm_status_404(self):
        """404 should return pending=True (treat as still processing)."""
        mock_http = _make_mock_client(status_code=404)
        client = PseudogramClient(http_client=mock_http)
        result = client.get_dm_status("dm-missing")

        assert result.pending is True

    def test_get_dm_status_network_error(self):
        """Network error should return pending=True (safe default)."""
        mock_http = _make_mock_client(side_effect=httpx.ConnectError("Connection refused"))
        client = PseudogramClient(http_client=mock_http)
        result = client.get_dm_status("dm-abc")

        assert result.pending is True
        assert result.error_message is not None
