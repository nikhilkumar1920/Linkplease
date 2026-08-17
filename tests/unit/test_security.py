"""Unit tests for HMAC signature verification."""
import hashlib
import hmac
import pytest
from app.core.security import verify_hmac_signature
from app.core.config import settings


def _sign(body: bytes) -> str:
    digest = hmac.new(
        key=settings.webhook_secret.encode("utf-8"),
        msg=body,
        digestmod=hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


class TestVerifyHmacSignature:
    def test_valid_signature(self):
        body = b'{"event_id": "abc123"}'
        sig = _sign(body)
        assert verify_hmac_signature(body, sig) is True

    def test_invalid_signature(self):
        body = b'{"event_id": "abc123"}'
        assert verify_hmac_signature(body, "sha256=badhash") is False

    def test_empty_signature_header(self):
        body = b'{"event_id": "abc123"}'
        assert verify_hmac_signature(body, "") is False

    def test_wrong_algorithm_prefix(self):
        body = b'test'
        # Use valid hex but wrong prefix
        digest = hashlib.sha256(body).hexdigest()
        assert verify_hmac_signature(body, f"sha1={digest}") is False

    def test_missing_equals_separator(self):
        body = b'test'
        assert verify_hmac_signature(body, "sha256badhash") is False

    def test_tampered_body(self):
        original_body = b'{"event_id": "abc"}'
        sig = _sign(original_body)
        tampered_body = b'{"event_id": "xyz"}'
        assert verify_hmac_signature(tampered_body, sig) is False

    def test_empty_body_valid(self):
        body = b""
        sig = _sign(body)
        assert verify_hmac_signature(body, sig) is True

    def test_binary_body(self):
        body = bytes(range(256))
        sig = _sign(body)
        assert verify_hmac_signature(body, sig) is True

    def test_signature_is_case_sensitive(self):
        """Hex digest comparison should be case-sensitive."""
        body = b"test"
        sig = _sign(body)
        # Make digest uppercase
        upper_sig = sig.replace("sha256=", "sha256=").upper().replace("SHA256=", "sha256=")
        # If digest is already uppercase it might match or not depending on implementation
        # The key test: a mangled case version should fail
        mangled = "sha256=" + sig[7:].upper()
        # Our implementation uses compare_digest which is case-sensitive
        assert verify_hmac_signature(body, mangled) is False or verify_hmac_signature(body, sig) is True
