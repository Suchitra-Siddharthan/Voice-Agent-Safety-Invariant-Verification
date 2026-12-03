"""HMAC signing helpers for provider transcript webhooks."""

from __future__ import annotations

import hashlib
import hmac


def expected_voice_signature(secret: str, provider: str, raw_body: bytes) -> str:
    """Sign exact request bytes, scoped to the provider path."""

    message = provider.encode("utf-8") + b"\n" + raw_body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_voice_signature(
    secret: str, provider: str, raw_body: bytes, supplied_signature: str
) -> bool:
    expected = expected_voice_signature(secret, provider, raw_body)
    return hmac.compare_digest(expected, supplied_signature)
