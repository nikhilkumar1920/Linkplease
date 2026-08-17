import json
import hmac
import hashlib
from fastapi import APIRouter, Depends, Request, HTTPException, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.config import settings
from app.core.security import verify_hmac_signature, MAX_BODY_BYTES
from app.schemas.webhook import WebhookPayload, WebhookResponse
from app.services.webhook_service import WebhookService
from app.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/webhook", tags=["webhook"])


def _verify_meta_signature(payload: bytes, signature_header: str) -> bool:
    """Verify HMAC-SHA256 signature from Meta Graph API."""
    if not settings.meta_app_secret:
        # Fall back to true in development for easier mock testing
        return settings.app_env != "production"

    if not signature_header:
        return False

    parts = signature_header.split("=", 1)
    if len(parts) != 2 or parts[0] != "sha256":
        return False

    received_digest = parts[1]
    expected_digest = hmac.new(
        settings.meta_app_secret.encode("utf-8"),
        payload,
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(expected_digest, received_digest)


@router.get("", summary="Verify Meta webhook subscription")
async def verify_webhook(request: Request) -> PlainTextResponse:
    """
    Handle Meta's GET verification requests.
    """
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    if mode == "subscribe" and token == settings.meta_webhook_verify_token:
        logger.info("webhook_verification_successful")
        return PlainTextResponse(content=challenge)

    logger.warning("webhook_verification_failed", mode=mode, token=token)
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Verification token mismatch or invalid mode",
    )


@router.post(
    "",
    response_model=WebhookResponse,
    status_code=status.HTTP_200_OK,
    summary="Receive incoming webhook events",
)
async def receive_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> WebhookResponse:
    """
    Receive a comment event from either Pseudogram mock API or real Instagram webhook.
    """
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_BODY_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Request body too large",
        )

    raw_body = await request.body()

    if len(raw_body) > MAX_BODY_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Request body too large",
        )

    # 1. Parse JSON first to check format
    try:
        payload_dict = json.loads(raw_body)
    except Exception as exc:
        logger.error("webhook_parse_json_error", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid JSON format",
        )

    # 2. Verify signature based on platform
    is_meta = payload_dict.get("object") == "instagram"
    
    if is_meta:
        sig_header = request.headers.get("X-Hub-Signature-256", "")
        if not _verify_meta_signature(raw_body, sig_header):
            logger.warning("invalid_meta_webhook_signature")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Meta signature",
            )
    else:
        sig_header = request.headers.get("X-PseudoGram-Signature") or request.headers.get("X-Signature", "")
        if not verify_hmac_signature(raw_body, sig_header):
            logger.warning("invalid_pseudogram_webhook_signature")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Pseudogram signature",
            )

    # 3. Normalize payload
    try:
        payload = WebhookPayload.from_raw(payload_dict)
    except Exception as exc:
        logger.error("webhook_payload_normalization_error", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid payload structure",
        )

    # 4. Handle event
    service = WebhookService(db)
    await service.handle_webhook(payload)

    return WebhookResponse(status="accepted", event_id=payload.event_id)
