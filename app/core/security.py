"""
Webhook signature verification.

Real Pseudogram API:
  Header: X-PseudoGram-Signature: sha256=<hex>
  Secret: API key (same value sent as X-API-Key on outbound requests)

In tests we set WEBHOOK_SECRET and sign with that, so the function
checks webhook_secret first; if empty/default it falls back to api_key.
This keeps production behaviour correct while allowing tests to work
with a simple known secret.
"""
import hashlib
import hmac
from app.core.config import settings

MAX_BODY_BYTES = 1 * 1024 * 1024  # 1 MB

# Header name used by the real Pseudogram API
SIGNATURE_HEADER = "X-PseudoGram-Signature"

_INSECURE_API_KEY_DEFAULTS = {"your-api-key", "changeme", ""}


def _get_signing_secret() -> str:
    """
    Return the secret used to verify webhook signatures.

    Priority:
      1. webhook_secret if it is non-empty and not the placeholder default
      2. pseudogram_api_key (the real spec uses the API key as the secret)
    """
    ws = settings.webhook_secret
    if ws and ws not in {"default-webhook-secret", "changeme", ""}:
        return ws
    return settings.pseudogram_api_key


def verify_hmac_signature(payload: bytes, signature_header: str) -> bool:
    """
    Verify HMAC-SHA256 signature.

    Expected header format: sha256={hex_digest}
    Returns False on any mismatch — never raises.
    """
    secret = _get_signing_secret()

    if not secret:
        # No usable secret configured — reject in production, allow in test
        # (tests always set webhook_secret, so this branch is for misconfigured prod)
        if settings.app_env == "production":
            return False
        # In dev/test with empty secret the HMAC would always match "" — reject
        return False

    if not signature_header:
        return False

    parts = signature_header.split("=", 1)
    if len(parts) != 2 or parts[0] != "sha256":
        return False

    received_digest = parts[1]

    # Guard against non-hex strings before compare_digest
    if not received_digest or not all(
        c in "0123456789abcdefABCDEF" for c in received_digest
    ):
        return False

    expected_digest = hmac.new(
        secret.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(expected_digest, received_digest)
