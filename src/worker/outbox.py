"""Transactional outbox polling and broker publication."""

from __future__ import annotations

import time
import logging
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from src.core.config import settings
from src.db.models import JobStatus, OutboxEvent, OutboxStatus, ProcessingJob

logger = logging.getLogger(__name__)


def _configure_dispatch_isolation(session) -> None:
    """Avoid MySQL next-key gap locks blocking concurrent outbox inserts."""

    if session.get_bind().dialect.name == "mysql":
        # The dispatcher locks a range of PENDING rows with SKIP LOCKED. Under
        # MySQL's default REPEATABLE READ this can also lock adjacent gaps and
        # stall API inserts into the same table until the transaction commits.
        session.connection(execution_options={"isolation_level": "READ COMMITTED"})


def dispatch_once(
    session_factory: sessionmaker,
    sender: Callable[[str, dict], None],
    limit: int | None = None,
) -> tuple[int, int]:
    """Publish a batch; return (published, deferred) counts.

    Sending precedes the database mark, so a process crash can cause redelivery.
    Consumers must remain idempotent, as they do in the worker claim path.
    """

    published = deferred = 0
    now = datetime.now(timezone.utc)
    with session_factory() as session:
        _configure_dispatch_isolation(session)
        events = session.scalars(
            select(OutboxEvent)
            .where(OutboxEvent.status == OutboxStatus.PENDING, OutboxEvent.available_at <= now)
            .order_by(OutboxEvent.created_at, OutboxEvent.id)
            .limit(limit or settings.outbox_batch_size)
            .with_for_update(skip_locked=True)
        ).all()
        for event in events:
            try:
                sender(event.event_type, event.payload)
            except Exception as exc:
                event.attempt_count += 1
                retry_delay = min(2 ** min(event.attempt_count, 9), 300)
                event.available_at = now + timedelta(seconds=retry_delay)
                logger.warning(
                    "Outbox publication failed; event will be retried",
                    extra={
                        "outbox_event_id": event.id,
                        "event_type": event.event_type,
                        "attempt": event.attempt_count,
                        "error_type": type(exc).__name__,
                    },
                )
                deferred += 1
            else:
                job = session.scalar(
                    select(ProcessingJob)
                    .where(ProcessingJob.id == event.aggregate_id)
                    .with_for_update()
                )
                if job is not None and job.status == JobStatus.RECEIVED:
                    job.status = JobStatus.QUEUED
                    job.updated_at = now
                event.status = OutboxStatus.PUBLISHED
                event.published_at = now
                published += 1
        session.commit()
    return published, deferred


def run_dispatcher() -> None:
    """Poll continuously in the dedicated dispatcher container."""

    from src.db.session import SessionLocal
    from src.worker.celery_app import celery_app

    def send(event_type: str, payload: dict) -> None:
        celery_app.send_task("src.worker.tasks.process_job", args=[payload["job_id"]])

    while True:
        published, deferred = dispatch_once(SessionLocal, send)
        if published == 0 and deferred == 0:
            time.sleep(1)


if __name__ == "__main__":
    run_dispatcher()
