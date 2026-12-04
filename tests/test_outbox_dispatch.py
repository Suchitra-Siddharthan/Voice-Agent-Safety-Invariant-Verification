from types import SimpleNamespace
from unittest.mock import Mock

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.db.base import Base
from src.db.models import (
    Conversation,
    JobStatus,
    OutboxEvent,
    OutboxStatus,
    ProcessingJob,
)
from src.worker.outbox import _configure_dispatch_isolation, dispatch_once


def _factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def test_mysql_outbox_dispatch_uses_read_committed() -> None:
    session = Mock()
    session.get_bind.return_value = SimpleNamespace(
        dialect=SimpleNamespace(name="mysql")
    )

    _configure_dispatch_isolation(session)

    session.connection.assert_called_once_with(
        execution_options={"isolation_level": "READ COMMITTED"}
    )


def test_non_mysql_outbox_dispatch_keeps_default_isolation() -> None:
    session = Mock()
    session.get_bind.return_value = SimpleNamespace(
        dialect=SimpleNamespace(name="sqlite")
    )

    _configure_dispatch_isolation(session)

    session.connection.assert_not_called()


def test_dispatcher_marks_success_and_defers_failed_publish() -> None:
    factory = _factory()
    with factory() as session:
        session.add_all(
            [
                OutboxEvent(event_type="ok", aggregate_id="job-1", payload={"job_id": "job-1"}),
                OutboxEvent(event_type="fail", aggregate_id="job-2", payload={"job_id": "job-2"}),
            ]
        )
        session.commit()

    sent = []

    def sender(event_type, payload):
        if event_type == "fail":
            raise RuntimeError("broker unavailable")
        sent.append((event_type, payload))

    assert dispatch_once(factory, sender) == (1, 1)
    assert sent == [("ok", {"job_id": "job-1"})]
    with factory() as session:
        events = {event.event_type: event for event in session.scalars(select(OutboxEvent)).all()}
        assert events["ok"].status == OutboxStatus.PUBLISHED
        assert events["ok"].published_at is not None
        assert events["fail"].status == OutboxStatus.PENDING
        assert events["fail"].attempt_count == 1


def test_successful_publish_advances_received_job_to_queued() -> None:
    factory = _factory()
    with factory() as session:
        conversation = Conversation(
            id="conversation-1", idempotency_key="key-1", transcript={"turns": []}
        )
        job = ProcessingJob(
            id="job-1", conversation=conversation, status=JobStatus.RECEIVED
        )
        event = OutboxEvent(
            event_type="transcript.process",
            aggregate_id="job-1",
            payload={"job_id": "job-1"},
        )
        session.add_all([conversation, job, event])
        session.commit()

    dispatch_once(factory, lambda _event_type, _payload: None)
    with factory() as session:
        job = session.get(ProcessingJob, "job-1")
        assert job is not None
        assert job.status == JobStatus.QUEUED
