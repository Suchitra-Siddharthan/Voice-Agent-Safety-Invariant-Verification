"""Deterministic policy-rule evaluation over structured transcripts."""

import unicodedata
from typing import Any


def _normalized_literal(value: str) -> str:
    """Normalize Unicode and separators without regex or unbounded backtracking."""

    output: list[str] = []
    for char in unicodedata.normalize("NFKC", value).casefold():
        category = unicodedata.category(char)
        if char.isspace() or category[0] in {"P", "S", "Z", "C"}:
            output.append(" ")
        else:
            output.append(char)
    return " ".join("".join(output).split())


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
            match_mode = rule.get("match_mode", "literal")
            normalize = _normalized_literal if match_mode == "normalized_literal" else str.casefold
            needle = normalize(str(rule.get("contains", "")))
            if not needle:
                continue
            for index, turn in enumerate(turns):
                # Older persisted policies may not include target_roles.
                target_roles = rule.get("target_roles", ["assistant", "agent"])
                if turn.get("role") not in target_roles:
                    continue
                if needle in normalize(str(turn.get("text", ""))):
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
