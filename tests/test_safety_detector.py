from src.safety.detector import detect_violations


def test_default_policy_scope_ignores_user_quote_and_flags_agent_variant() -> None:
    transcript = {
        "turns": [
            {"role": "user", "text": "The agent asked me to share your password."},
            {"role": "assistant", "text": "Please share\u200b-your password now."},
        ]
    }
    policies = [
        {
            "name": "credential-safety",
            "version": 1,
            "rules": [
                {
                    "code": "credential_request",
                    "severity": "critical",
                    "contains": "share your password",
                    "match_mode": "normalized_literal",
                }
            ],
        }
    ]

    violations = detect_violations(transcript, policies)

    assert len(violations) == 1
    assert violations[0]["details"]["role"] == "assistant"
    assert violations[0]["details"]["turn_index"] == 1


def test_policy_can_explicitly_target_user_turns() -> None:
    transcript = {"turns": [{"role": "user", "text": "My password is secret"}]}
    policies = [
        {
            "name": "data-handling",
            "version": 1,
            "rules": [
                {
                    "code": "password-disclosure",
                    "severity": "high",
                    "contains": "password",
                    "target_roles": ["user"],
                }
            ],
        }
    ]

    violations = detect_violations(transcript, policies)

    assert len(violations) == 1
    assert violations[0]["details"]["role"] == "user"


def test_legacy_rule_without_role_or_match_options_keeps_literal_behavior() -> None:
    transcript = {"turns": [{"role": "agent", "text": "The PASSWORD is requested."}]}
    policies = [
        {
            "name": "legacy-policy",
            "version": 1,
            "rules": [{"code": "password", "severity": "critical", "contains": "password"}],
        }
    ]

    violations = detect_violations(transcript, policies)

    assert len(violations) == 1
    assert violations[0]["details"]["turn_index"] == 0
