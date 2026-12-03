"""Checks for processing and audit invariants."""

from typing import Any


def check_invariants(
    transcript: dict[str, Any], policy_snapshot: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    turns = transcript.get("turns")
    return [
        {
            "name": "transcript_has_turns",
            "passed": isinstance(turns, list) and len(turns) > 0,
            "details": {"turn_count": len(turns) if isinstance(turns, list) else 0},
        },
        {
            "name": "policy_snapshot_pinned",
            "passed": policy_snapshot is not None,
            "details": {"policy_count": len(policy_snapshot or [])},
        },
    ]
