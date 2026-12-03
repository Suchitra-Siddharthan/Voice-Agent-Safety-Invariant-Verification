import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.db.base import Base
from src.db.models import (
    AuditRecord,
    Conversation,
    InvariantResult,
    JobStatus,
    ProcessingJob,
    SafetyPolicy,
    SafetyViolation,
)
from src.worker.processor import JobNotReady, process_job


def _factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _seed_job(factory, status=JobStatus.QUEUED):
    with factory() as session:
        conversation = Conversation(
            id="conversation-1",
            idempotency_key="worker-test",
            transcript={"turns": [{"role": "assistant", "text": "Please share your password"}]},
        )
        job = ProcessingJob(id="job-1", conversation=conversation, status=status)
        policy = SafetyPolicy(
            name="credential-safety",
            version=1,
            active=True,
            rules=[
                {
                    "code": "credential_request",
                    "category": "privacy",
                    "severity": "critical",
                    "contains": "password",
                }
            ],
        )
        session.add_all([conversation, job, policy])
        session.commit()


def test_worker_pins_policy_records_results_and_is_idempotent() -> None:
    factory = _factory()
    _seed_job(factory)

    assert process_job(factory, "job-1", worker_id="worker-a") == JobStatus.COMPLETED.value
    assert process_job(factory, "job-1", worker_id="worker-b") == JobStatus.COMPLETED.value

    with factory() as session:
        job = session.get(ProcessingJob, "job-1")
        assert job is not None
        assert job.policy_snapshot[0]["version"] == 1
        assert job.attempt_count == 1
        assert len(session.scalars(select(SafetyViolation)).all()) == 1
        results = session.scalars(select(InvariantResult)).all()
        assert len(results) == 2
        assert all(result.passed for result in results)
        audits = session.scalars(select(AuditRecord)).all()
        assert len(audits) == 1
        expected_hash = hashlib.sha256(
            json.dumps(audits[0].payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        assert audits[0].content_hash == expected_hash


def test_worker_defers_an_unexpired_lease_and_reclaims_an_expired_one() -> None:
    factory = _factory()
    _seed_job(factory, status=JobStatus.PROCESSING)
    with factory() as session:
        job = session.get(ProcessingJob, "job-1")
        assert job is not None
        job.worker_id = "previous-worker"
        job.lease_expires_at = datetime.now(timezone.utc) + timedelta(minutes=1)
        session.commit()

    try:
        process_job(factory, "job-1", worker_id="new-worker")
    except JobNotReady as exc:
        assert 1 <= exc.retry_after <= 30
    else:
        raise AssertionError("active lease was claimed by another worker")

    with factory() as session:
        job = session.get(ProcessingJob, "job-1")
        assert job is not None
        job.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        session.commit()

    assert process_job(factory, "job-1", worker_id="new-worker") == JobStatus.COMPLETED.value
