"""Lease-protected, idempotent job processing orchestration."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from src.core.config import settings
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
from src.safety.detector import detect_violations
from src.safety.invariants import check_invariants


class JobNotReady(Exception):
    """The job is still queued or owned by another unexpired worker."""

    def __init__(self, retry_after: int = 2) -> None:
        self.retry_after = max(1, retry_after)
        super().__init__("Job cannot be claimed yet")


class JobNotFound(Exception):
    """The outbox event refers to a job that is not visible yet."""


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _active_policy_snapshot(session) -> list[dict[str, Any]]:
    policies = session.scalars(
        select(SafetyPolicy)
        .where(SafetyPolicy.active.is_(True))
        .order_by(SafetyPolicy.name, SafetyPolicy.version)
    ).all()
    return [
        {"name": policy.name, "version": policy.version, "rules": policy.rules}
        for policy in policies
    ]


def _claim_job(session_factory: sessionmaker, job_id: str, worker_id: str):
    now = datetime.now(timezone.utc)
    with session_factory() as session:
        job = session.scalar(
            select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update()
        )
        if job is None:
            raise JobNotFound(job_id)
        if job.status in (JobStatus.COMPLETED, JobStatus.FAILED):
            return None
        if job.status == JobStatus.RECEIVED:
            raise JobNotReady()
        if job.status == JobStatus.PROCESSING and job.lease_expires_at is not None:
            remaining = (_utc(job.lease_expires_at) - now).total_seconds()
            if remaining > 0:
                raise JobNotReady(min(int(remaining) + 1, 30))

        job.status = JobStatus.PROCESSING
        job.worker_id = worker_id
        job.lease_expires_at = now + timedelta(seconds=settings.job_lease_seconds)
        job.attempt_count += 1
        if job.policy_snapshot is None:
            job.policy_snapshot = _active_policy_snapshot(session)
        conversation = session.get(Conversation, job.conversation_id)
        if conversation is None:
            raise JobNotFound(f"conversation for job {job_id}")
        snapshot = (conversation.transcript, job.policy_snapshot, job.attempt_count)
        session.commit()
        return snapshot


def process_job(session_factory: sessionmaker, job_id: str, worker_id: str | None = None) -> str:
    """Process one delivery, safely ignoring completed or permanently failed jobs."""

    worker_id = worker_id or str(uuid.uuid4())
    snapshot = _claim_job(session_factory, job_id, worker_id)
    if snapshot is None:
        with session_factory() as session:
            job = session.get(ProcessingJob, job_id)
            return job.status.value if job is not None else "MISSING"

    transcript, policies, attempt = snapshot
    try:
        violations = detect_violations(transcript, policies)
        invariant_results = check_invariants(transcript, policies)
        if any(not result["passed"] for result in invariant_results):
            raise ValueError("One or more processing invariants failed")
    except Exception as exc:
        return _record_processing_failure(session_factory, job_id, worker_id, attempt, exc)

    payload = {
        "job_id": job_id,
        "status": JobStatus.COMPLETED.value,
        "policy_snapshot": policies,
        "violations": violations,
        "invariants": invariant_results,
    }
    content_hash = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    now = datetime.now(timezone.utc)
    with session_factory() as session:
        job = session.scalar(
            select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update()
        )
        if (
            job is None
            or job.status != JobStatus.PROCESSING
            or job.worker_id != worker_id
            or job.lease_expires_at is None
            or _utc(job.lease_expires_at) <= now
        ):
            return "STALE"
        session.add_all(
            [
                SafetyViolation(job_id=job_id, **violation) for violation in violations
            ]
            + [
                InvariantResult(
                    job_id=job_id,
                    invariant_name=result["name"],
                    passed=result["passed"],
                    details=result["details"],
                )
                for result in invariant_results
            ]
        )
        session.add(
            AuditRecord(
                job_id=job_id,
                event_type="job.completed",
                payload=payload,
                content_hash=content_hash,
            )
        )
        job.status = JobStatus.COMPLETED
        job.worker_id = None
        job.lease_expires_at = None
        job.last_error = None
        job.updated_at = now
        session.commit()
    return JobStatus.COMPLETED.value


def _record_processing_failure(
    session_factory: sessionmaker, job_id: str, worker_id: str, attempt: int, error: Exception
) -> str:
    now = datetime.now(timezone.utc)
    with session_factory() as session:
        job = session.scalar(
            select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update()
        )
        if (
            job is None
            or job.status != JobStatus.PROCESSING
            or job.worker_id != worker_id
            or job.lease_expires_at is None
            or _utc(job.lease_expires_at) <= now
        ):
            return "STALE"
        job.last_error = f"{type(error).__name__}: {error}"[:2000]
        job.worker_id = None
        job.lease_expires_at = None
        job.updated_at = now
        if attempt < settings.job_max_attempts:
            job.status = JobStatus.QUEUED
            session.add(
                OutboxEvent(
                    event_type="transcript.process.retry",
                    aggregate_id=job_id,
                    payload={"job_id": job_id},
                )
            )
            result = JobStatus.QUEUED.value
        else:
            job.status = JobStatus.FAILED
            payload = {"job_id": job_id, "status": JobStatus.FAILED.value, "error": job.last_error}
            digest = hashlib.sha256(
                json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            session.add(
                AuditRecord(
                    job_id=job_id,
                    event_type="job.failed",
                    payload=payload,
                    content_hash=digest,
                )
            )
            result = JobStatus.FAILED.value
        session.commit()
    return result
