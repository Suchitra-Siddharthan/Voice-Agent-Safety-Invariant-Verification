from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.dependencies import get_db
from src.db.base import Base
from src.db.models import AuditRecord
from src.main import app
from src.worker.outbox import dispatch_once
from src.worker.processor import process_job


def test_policy_ingestion_outbox_worker_and_audit_pipeline() -> None:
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

    app.dependency_overrides.clear()
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        policy = client.post(
            "/api/v1/policies",
            json={
                "name": "credential-safety",
                "version": 1,
                "rules": [
                    {
                        "code": "password_request",
                        "category": "privacy",
                        "severity": "critical",
                        "contains": "password",
                    }
                ],
            },
        )
        assert policy.status_code == 201

        ingested = client.post(
            "/api/v1/conversations",
            headers={"Idempotency-Key": "pipeline-call-001"},
            json={"turns": [{"role": "assistant", "text": "Please tell me your password"}]},
        )
        assert ingested.status_code == 202
        job_id = ingested.json()["job_id"]
        dispatched = []
        assert dispatch_once(factory, lambda event_type, payload: dispatched.append((event_type, payload))) == (1, 0)
        assert dispatched == [("transcript.process", {"job_id": job_id})]
        assert process_job(factory, job_id, worker_id="integration-worker") == "COMPLETED"

        report = client.get(f"/api/v1/jobs/{job_id}")
        assert report.status_code == 200
        body = report.json()
        assert body["status"] == "COMPLETED"
        assert body["policy_snapshot"][0]["version"] == 1
        assert body["violations"][0]["rule_code"] == "password_request"
        assert len(body["audit"]["content_hash"]) == 64
        assert body["audit"]["integrity_valid"] is True

        with factory() as session:
            audit = session.scalar(select(AuditRecord).where(AuditRecord.job_id == job_id))
            assert audit is not None
            audit.payload = {**audit.payload, "status": "ALTERED"}
            session.commit()
        tampered_report = client.get(f"/api/v1/jobs/{job_id}")
        assert tampered_report.json()["audit"]["integrity_valid"] is False
    finally:
        app.dependency_overrides.clear()
