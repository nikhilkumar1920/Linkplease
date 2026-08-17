import httpx
from typing import Optional, Dict, Any
from dataclasses import dataclass
from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class DmSendResult:
    """Result of an Instagram Send API call."""
    success: bool = False
    dm_id: Optional[str] = None
    rate_limited: bool = False
    retry_after_seconds: int = 60
    server_error: bool = False
    permanent_failure: bool = False
    error_message: Optional[str] = None


class InstagramClient:
    """
    HTTP client for the Instagram Graph API (Send API).
    """

    def __init__(self) -> None:
        self._base_url = "https://graph.facebook.com/v20.0"
        self._timeout = 30.0

    def send_dm(
        self,
        recipient_user_id: str,
        message: str,
        page_access_token: str,
        comment_id: Optional[str] = None,
    ) -> DmSendResult:
        """
        Send a DM using the Instagram Graph API.

        If comment_id is provided, the API replies directly to the comment to initiate/continue the thread.
        """
        url = f"{self._base_url}/me/messages"
        
        # Build payload according to Instagram Graph API spec
        payload: Dict[str, Any] = {
            "message": {
                "text": message
            }
        }
        
        if comment_id:
            payload["recipient"] = {"comment_id": comment_id}
        else:
            payload["recipient"] = {"id": recipient_user_id}

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {page_access_token}"
        }

        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(url, headers=headers, json=payload)

            logger.info(
                "instagram_send_dm_response",
                status_code=response.status_code,
                comment_id=comment_id,
                recipient_user_id=recipient_user_id,
            )

            if response.status_code == 200:
                data = response.json()
                # Meta returns message_id in recipient_id / message_id format
                dm_id = data.get("message_id") or data.get("recipient_id")
                return DmSendResult(success=True, dm_id=dm_id)

            else:
                error_data = response.json().get("error", {})
                error_msg = error_data.get("message", "Unknown error")
                error_code = error_data.get("code")
                error_subcode = error_data.get("error_subcode")

                # Handle specific Meta API error codes
                # 4 / 17 / 32: Rate limiting / API limit exceeded
                if error_code in (4, 17, 32) or response.status_code == 429:
                    return DmSendResult(
                        rate_limited=True,
                        retry_after_seconds=60,
                        error_message=f"Rate limit exceeded: {error_msg}",
                    )
                # 190: Access token expired / revoked / invalid
                elif error_code == 190:
                    return DmSendResult(
                        permanent_failure=True,
                        error_message=f"Invalid/Expired Page Access Token: {error_msg}",
                    )
                # Other 4xx client errors are permanent failures
                elif 400 <= response.status_code < 500:
                    return DmSendResult(
                        permanent_failure=True,
                        error_message=f"Client error ({response.status_code}): {error_msg} (code: {error_code}, sub: {error_subcode})",
                    )
                else:
                    return DmSendResult(
                        server_error=True,
                        error_message=f"Meta server error ({response.status_code}): {error_msg}",
                    )

        except httpx.TimeoutException as exc:
            logger.error("instagram_send_dm_timeout", error=str(exc))
            return DmSendResult(server_error=True, error_message="Request timed out")

        except Exception as exc:
            logger.error("instagram_send_dm_exception", error=str(exc))
            return DmSendResult(
                server_error=True,
                error_message=f"Unexpected connection error: {str(exc)}",
            )
