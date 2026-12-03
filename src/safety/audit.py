"""Canonical audit-payload hashing and integrity verification."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any


def payload_hash(payload: Any) -> str:
    """Hash JSON-compatible data using stable key and separator ordering."""

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_payload_hash(payload: Any, expected_hash: str) -> bool:
    """Return false for changed or malformed payloads without leaking an error."""

    try:
        actual_hash = payload_hash(payload)
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(actual_hash, expected_hash)
