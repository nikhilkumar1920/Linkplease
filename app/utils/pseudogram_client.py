"""
Pseudogram API client matching the real spec exactly.

Endpoints:
  POST /v1/dm/send          — send a DM
  GET  /v1/dm/{dm_id}       — poll delivery status

Auth: X-API-Key header (not Authorization: Bearer).
Rate limit: 10 requests per rolling 60 seconds.
  On 429, read Retry-After header and surface it so callers can back off.
"""
from dataclasses import dataclass
from typing import Optional

import httpx

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

SEND_DM_PATH = "/v1/dm/send"
GET_DM_STATUS_PATH = "/v1/dm/{dm_id}"


@dataclass
class DmSendResult:
    """Result of a POST /v1/dm/send call."""
    success: bool = False           # 202 – accepted/queued
    dm_id: Optional[str] = None
    rate_limited: bool = False      # 429
    retry_after_seconds: int = 60   # from Retry-After header on 429
    server_error: bool = False      # 500
    permanent_failure: bool = False # 400
    error_message: Optional[str] = None


@dataclass
class DmStatusResult:
    """Result of a GET /v1/dm/{dm_id} call."""
    delivered: bool = False
    failed: bool = False
    pending: bool = False
    error_message: Optional[str] = None


class PseudogramClient:
    """
    HTTP client for the Pseudogram API.

    Args:
        http_client: Optional pre-configured httpx.Client for testing.
                     If None, a new client is created per request.
    """

    def __init__(self, http_client: Optional[httpx.Client] = None) -> None:
        self._base_url = settings.pseudogram_api_url.rstrip("/")
        self._api_key = settings.pseudogram_api_key
        self._timeout = 30.0
        self._http_client = http_client

    def _build_headers(self, idempotency_key: Optional[str] = None) -> dict:
        """Build request headers. Auth is X-API-Key per the real spec."""
        headers: dict = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self._api_key:
            headers["X-API-Key"] = self._api_key
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _execute_request(
        self, method: str, url: str, headers: dict, **kwargs
    ) -> httpx.Response:
        if self._http_client is not None:
            return self._http_client.request(method, url, headers=headers, **kwargs)
        with httpx.Client(timeout=self._timeout) as client:
            return client.request(method, url, headers=headers, **kwargs)

    def send_dm(
        self,
        user_id: str,
        message: str,
        idempotency_key: str,
        comment_id: str = "",
    ) -> DmSendResult:
        """
        POST /v1/dm/send

        Request body per the real spec:
          { "recipient_user_id": "...", "message": "...", "comment_id": "..." }

        comment_id defaults to "" for callers that don't have one (tests).

        Responses:
          202  DM queued → success, dm_id returned
          400  Bad payload → permanent failure, do not retry
          429  Rate limited → retry after Retry-After seconds
          500  Server error → retry with backoff
        """
        url = f"{self._base_url}{SEND_DM_PATH}"
        body = {
            "recipient_user_id": user_id,
            "message": message,
            "comment_id": comment_id,
        }
        headers = self._build_headers(idempotency_key=idempotency_key)

        try:
            response = self._execute_request("POST", url, headers=headers, json=body)

            logger.info(
                "pseudogram_send_dm",
                status_code=response.status_code,
                user_id=user_id,
                comment_id=comment_id,
                idempotency_key=idempotency_key,
            )

            if response.status_code == 202:
                data = response.json()
                return DmSendResult(success=True, dm_id=data.get("dm_id"))

            elif response.status_code == 400:
                return DmSendResult(
                    permanent_failure=True,
                    error_message=f"Bad request: {response.text[:200]}",
                )

            elif response.status_code == 429:
                # Read Retry-After header; fall back to 60 s
                retry_after = 60
                try:
                    retry_after = int(response.headers.get("Retry-After", "60"))
                except (ValueError, TypeError):
                    pass
                return DmSendResult(
                    rate_limited=True,
                    retry_after_seconds=retry_after,
                    error_message=f"Rate limited — retry after {retry_after}s",
                )

            elif response.status_code >= 500:
                return DmSendResult(
                    server_error=True,
                    error_message=f"Pseudogram server error: {response.status_code}",
                )

            else:
                return DmSendResult(
                    permanent_failure=True,
                    error_message=f"Unexpected response: {response.status_code}",
                )

        except httpx.TimeoutException as exc:
            logger.error("pseudogram_send_dm_timeout", error=str(exc))
            return DmSendResult(server_error=True, error_message="Request timed out")

        except httpx.RequestError as exc:
            logger.error("pseudogram_send_dm_network_error", error=str(exc))
            return DmSendResult(
                server_error=True,
                error_message=f"Network error: {str(exc)}",
            )

    def get_dm_status(self, dm_id: str) -> DmStatusResult:
        """
        GET /v1/dm/{dm_id}

        Status values: queued | delivered | failed
        Terminal: delivered, failed.
        Reads do not count against the rate limit.
        """
        url = f"{self._base_url}{GET_DM_STATUS_PATH.format(dm_id=dm_id)}"
        headers = self._build_headers()

        try:
            response = self._execute_request("GET", url, headers=headers)

            if response.status_code == 200:
                data = response.json()
                s = data.get("status", "").lower()
                return DmStatusResult(
                    delivered=s == "delivered",
                    failed=s == "failed",
                    pending=s in ("pending", "queued"),
                )

            elif response.status_code == 404:
                return DmStatusResult(pending=True)

            else:
                return DmStatusResult(
                    pending=True,
                    error_message=f"Unexpected status response: {response.status_code}",
                )

        except httpx.RequestError as exc:
            logger.error("pseudogram_get_dm_status_error", dm_id=dm_id, error=str(exc))
            return DmStatusResult(
                pending=True,
                error_message=f"Network error: {str(exc)}",
            )
