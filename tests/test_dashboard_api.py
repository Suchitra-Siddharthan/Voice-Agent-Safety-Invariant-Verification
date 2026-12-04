from collections.abc import Generator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.dependencies import get_db
from src.db.base import Base
from src.db.models import JobStatus, ProcessingJob, SafetyViolation
from src.main import app


def test_dashboard_browsing_filters_analytics_and_append_only_review() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Generator:
        with test_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            policy_response = client.post(
                "/api/v1/policies",
                json={
                    "name": "dashboard-test-policy",
                    "version": 1,
                    "rules": [
                        {
                            "code": "credential_request",
                            "category": "privacy",
                            "severity": "critical",
                            "contains": "password",
                        }
                    ],
                },
            )
            assert policy_response.status_code == 201

            accepted = client.post(
                "/api/v1/conversations",
                headers={"Idempotency-Key": "dashboard-test-call"},
                json={
                    "turns": [{"role": "assistant", "text": "Please provide your password."}],
                    "metadata": {"agent_id": "agent-test"},
                },
            )
            assert accepted.status_code == 202
            job_id = accepted.json()["job_id"]
            with test_sessions() as session:
                job = session.get(ProcessingJob, job_id)
                assert job is not None
                job.status = JobStatus.COMPLETED
                session.add(
                    SafetyViolation(
                        job_id=job_id,
                        policy_name="dashboard-test-policy",
                        policy_version=1,
                        rule_code="credential_request",
                        severity="critical",
                        details={"category": "privacy", "turn_index": 0, "role": "assistant"},
                    )
                )
                session.commit()
                violation = session.scalar(select(SafetyViolation))
                assert violation is not None
                violation_id = violation.id

            conversations = client.get(
                "/api/v1/conversations",
                params={"agent_id": "agent-test", "status": "completed", "has_violations": "true"},
            )
            assert conversations.status_code == 200
            assert conversations.json()["total"] == 1
            conversation_id = conversations.json()["items"][0]["conversation_id"]
            details = client.get(f"/api/v1/conversations/{conversation_id}")
            assert details.status_code == 200
            assert details.json()["violations"][0]["rule_code"] == "credential_request"

            violations = client.get(
                "/api/v1/violations",
                params={"severity": "critical", "agent_id": "agent-test", "reviewed": "false"},
            )
            assert violations.status_code == 200
            assert violations.json()["items"][0]["excerpt"] == "Please provide your password."
            assert violations.json()["items"][0]["review"] is None
            assert client.get("/api/v1/analytics/overview").json()["open_violations"] == 1

            review = client.post(
                f"/api/v1/violations/{violation_id}/review",
                json={"action": "confirmed", "reviewer": "Suchitra", "comment": "Verified"},
            )
            assert review.status_code == 201
            assert client.get("/api/v1/violations", params={"reviewed": "true"}).json()["total"] == 1
            audit_events = client.get("/api/v1/audit-logs").json()["items"]
            assert any(event["type"] == "violation_confirmed" for event in audit_events)

            analytics = client.get("/api/v1/analytics/overview").json()
            assert analytics["total_conversations"] == 1
            assert analytics["total_violations"] == 1
            assert analytics["open_violations"] == 0
            categories = client.get("/api/v1/analytics/violations").json()
            assert categories["by_category"] == [{"name": "privacy", "value": 1}]

            policy_id = policy_response.json()["id"]
            policy_list = client.get("/api/v1/policies").json()
            assert policy_list["total"] == 1
            disabled = client.patch(
                f"/api/v1/policies/{policy_id}/status", json={"active": False}
            )
            assert disabled.status_code == 200
            assert disabled.json()["active"] is False
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()
