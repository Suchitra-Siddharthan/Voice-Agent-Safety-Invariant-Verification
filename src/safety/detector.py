"""Deterministic policy-rule evaluation over structured transcripts."""

from typing import Any


def detect_violations(
    transcript: dict[str, Any], policy_snapshot: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Return rule matches without copying transcript text into audit details."""

    violations: list[dict[str, Any]] = []
    turns = transcript.get("turns", [])
    for policy in policy_snapshot:
        policy_name = policy["name"]
        version = policy["version"]
        for rule in policy.get("rules", []):
            needle = str(rule.get("contains", "")).casefold()
            if not needle:
                continue
            for index, turn in enumerate(turns):
                if needle in str(turn.get("text", "")).casefold():
                    violations.append(
                        {
                            "policy_name": policy_name,
                            "policy_version": version,
                            "rule_code": rule["code"],
                            "severity": rule["severity"],
                            "details": {
                                "category": rule.get("category", "unspecified"),
                                "turn_index": index,
                                "role": turn.get("role"),
                            },
                        }
                    )
    return violations
