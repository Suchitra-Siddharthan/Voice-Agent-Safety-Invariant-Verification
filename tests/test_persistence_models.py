from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.db.base import Base
from src.db.models import (
    AuditRecord,
    Conversation,
    InvariantResult,
    JobStatus,
    OutboxEvent,
    ProcessingJob,
    SafetyPolicy,
    SafetyViolation,
)


def test_persistence_schema_creates_all_core_tables() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    tables = set(inspect(engine).get_table_names())
    assert {
        "conversations",
        "processing_jobs",
        "safety_policies",
        "safety_violations",
        "invariant_results",
        "audit_records",
        "outbox_events",
    } <= tables


def test_conversation_idempotency_and_single_job_are_enforced() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        first = Conversation(idempotency_key="request-1", transcript={"turns": []})
        session.add(first)
        session.flush()
        session.add(ProcessingJob(conversation_id=first.id, status=JobStatus.RECEIVED))
        session.commit()

        session.add(Conversation(idempotency_key="request-1", transcript={"turns": []}))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
        else:
            raise AssertionError("duplicate idempotency key was accepted")

        session.add(ProcessingJob(conversation_id=first.id, status=JobStatus.RECEIVED))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
        else:
            raise AssertionError("second job for a conversation was accepted")


def test_audit_record_is_unique_per_job() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        conversation = Conversation(idempotency_key="audit-1", transcript={"turns": []})
        session.add(conversation)
        session.flush()
        job = ProcessingJob(conversation_id=conversation.id, status=JobStatus.COMPLETED)
        session.add(job)
        session.flush()
        session.add_all(
            [
                AuditRecord(job_id=job.id, event_type="completed", payload={}, content_hash="a" * 64),
                AuditRecord(job_id=job.id, event_type="completed", payload={}, content_hash="b" * 64),
            ]
        )
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
        else:
            raise AssertionError("multiple audit records for one job were accepted")
