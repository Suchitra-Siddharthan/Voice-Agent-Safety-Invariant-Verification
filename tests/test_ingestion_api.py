from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import Session, sessionmaker

from src.api.dependencies import get_db
from src.db.base import Base
from src.db.models import Conversation, JobStatus, OutboxEvent, ProcessingJob, SafetyPolicy
from src.main import app


def _client_and_factory():
    app.dependency_overrides.clear()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), factory


def test_ingestion_commits_conversation_job_and_outbox_together() -> None:
    client, factory = _client_and_factory()
    response = client.post(
        "/api/v1/conversations",
        headers={"Idempotency-Key": "call-001"},
        json={"turns": [{"role": "user", "text": "Hello"}]},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == JobStatus.RECEIVED.value
    assert body["duplicate"] is False
    details = client.get(f"/api/v1/jobs/{body['job_id']}")
    assert details.status_code == 200
    assert details.json()["status"] == JobStatus.RECEIVED.value
    assert details.json()["audit"] is None
    assert client.get("/api/v1/health").json()["status"] == "ok"
    metric_response = client.get("/api/v1/metrics")
    assert metric_response.status_code == 200
    assert 'yubi_jobs{status="RECEIVED"} 1.0' in metric_response.text

    with Session(factory.kw["bind"]) as session:
        assert session.scalar(select(func.count()).select_from(Conversation)) == 1
        assert session.scalar(select(func.count()).select_from(ProcessingJob)) == 1
        event = session.scalar(select(OutboxEvent))
        assert event is not None
        assert event.aggregate_id == body["job_id"]
        assert event.payload == {"job_id": body["job_id"]}

    app.dependency_overrides.clear()


def test_policy_versions_are_monotonic_and_only_latest_is_active() -> None:
    client, factory = _client_and_factory()
    first = client.post(
        "/api/v1/policies",
        json={
            "name": "privacy",
            "version": 1,
            "rules": [{"code": "secret", "severity": "critical", "contains": "password"}],
        },
    )
    second = client.post(
        "/api/v1/policies",
        json={
            "name": "privacy",
            "version": 2,
            "rules": [{"code": "secret", "severity": "high", "contains": "passcode"}],
        },
    )
    stale = client.post(
        "/api/v1/policies",
        json={"name": "privacy", "version": 2, "rules": []},
    )

    assert first.status_code == second.status_code == 201
    assert stale.status_code == 409
    with Session(factory.kw["bind"]) as session:
        versions = session.scalars(select(SafetyPolicy).order_by(SafetyPolicy.version)).all()
        assert [(policy.version, policy.active) for policy in versions] == [(1, False), (2, True)]

    app.dependency_overrides.clear()


def test_ingestion_replay_is_idempotent_and_mismatched_replay_conflicts() -> None:
    client, factory = _client_and_factory()
    headers = {"Idempotency-Key": "call-002"}
    first = client.post(
        "/api/v1/conversations", headers=headers,
        json={"turns": [{"role": "user", "text": "Hello"}]},
    )
    replay = client.post(
        "/api/v1/conversations", headers=headers,
        json={"turns": [{"role": "user", "text": "Hello"}]},
    )
    conflict = client.post(
        "/api/v1/conversations", headers=headers,
        json={"turns": [{"role": "user", "text": "Different"}]},
    )

    assert first.status_code == replay.status_code == 202
    assert replay.json()["duplicate"] is True
    assert replay.json()["job_id"] == first.json()["job_id"]
    assert conflict.status_code == 409
    with Session(factory.kw["bind"]) as session:
        assert session.scalar(select(func.count()).select_from(Conversation)) == 1
        assert session.scalar(select(func.count()).select_from(ProcessingJob)) == 1
        assert session.scalar(select(func.count()).select_from(OutboxEvent)) == 1

    app.dependency_overrides.clear()


def test_ingestion_rejects_empty_or_malformed_turns() -> None:
    client, _ = _client_and_factory()
    response = client.post(
        "/api/v1/conversations",
        headers={"Idempotency-Key": "call-003"},
        json={"turns": [{"role": "unknown", "text": "Hello"}]},
    )
    assert response.status_code == 422
    app.dependency_overrides.clear()


def test_ingestion_rejects_transcripts_over_the_aggregate_size_limit() -> None:
    client, _ = _client_and_factory()
    response = client.post(
        "/api/v1/conversations",
        headers={"Idempotency-Key": "call-too-large"},
        json={"turns": [{"role": "user", "text": "x" * 20_000} for _ in range(26)]},
    )
    assert response.status_code == 422
    app.dependency_overrides.clear()
