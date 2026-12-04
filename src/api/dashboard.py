"""Read and review APIs used by the VoiceGuard administration dashboard."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from redis import Redis
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from src.api.dependencies import get_db
from src.api.schemas import PolicyStatusInput, SafetyPolicyInput, ViolationReviewInput
from src.core.config import settings
from src.db.models import (
    AuditRecord,
    Conversation,
    InvariantResult,
    JobStatus,
    OutboxEvent,
    OutboxStatus,
    ProcessingJob,
    SafetyPolicy,
    SafetyViolation,
    ViolationReviewEvent,
)
from src.safety.audit import verify_payload_hash
from src.worker.celery_app import celery_app


router = APIRouter(prefix="/api/v1", tags=["dashboard"])


def _open_violation_count(session: Session) -> int:
    reviewed_ids = select(ViolationReviewEvent.violation_id).distinct()
    return session.scalar(
        select(func.count()).select_from(SafetyViolation).where(
            SafetyViolation.id.not_in(reviewed_ids)
        )
    ) or 0


@router.get("/integrations/voice")
def voice_integration_status(session: Session = Depends(get_db)) -> dict:
    """Return safe connection status without ever returning the webhook secret."""

    grouped = session.execute(
        select(
            Conversation.voice_provider,
            func.count(Conversation.id),
            func.max(Conversation.received_at),
        )
        .where(Conversation.voice_provider.is_not(None))
        .group_by(Conversation.voice_provider)
        .order_by(func.max(Conversation.received_at).desc())
        .limit(50)
    ).all()
    providers = [
        {"provider": name, "calls_received": total, "last_call_at": _iso(last_call)}
        for name, total, last_call in grouped
    ]
    return {
        "server_secret_configured": bool(settings.voice_webhook_secret),
        "endpoint_template": "/api/v1/voice-calls/{provider}/transcripts",
        "accepted_calls": sum(item["calls_received"] for item in providers),
        "providers": providers,
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _page(page: int, page_size: int) -> tuple[int, int]:
    return (page - 1) * page_size, page_size


def _job_summary(job: ProcessingJob) -> dict:
    return {
        "job_id": job.id,
        "conversation_id": job.conversation_id,
        "status": job.status.value,
        "attempt_count": job.attempt_count,
        "created_at": _iso(job.created_at),
        "updated_at": _iso(job.updated_at),
        "last_error": job.last_error,
    }


def _conversation_summary(conversation: Conversation, job: ProcessingJob, violation_count: int) -> dict:
    metadata = conversation.transcript.get("metadata", {})
    status = job.status.value
    return {
        "conversation_id": conversation.id,
        "job_id": job.id,
        "agent_id": metadata.get("agent_id"),
        "customer_id": metadata.get("customer_id"),
        "duration_seconds": metadata.get("duration_seconds"),
        "received_at": _iso(conversation.received_at),
        "status": status,
        "violation_count": violation_count,
        "safety_outcome": (
            "violation" if violation_count else "safe" if status == JobStatus.COMPLETED.value else "pending"
        ),
    }


def _conversation_query():
    violation_counts = (
        select(SafetyViolation.job_id.label("job_id"), func.count(SafetyViolation.id).label("count"))
        .group_by(SafetyViolation.job_id)
        .subquery()
    )
    return (
        select(
            Conversation,
            ProcessingJob,
            func.coalesce(violation_counts.c.count, 0).label("violation_count"),
        )
        .join(ProcessingJob, ProcessingJob.conversation_id == Conversation.id)
        .outerjoin(violation_counts, violation_counts.c.job_id == ProcessingJob.id)
    )


@router.get("/conversations")
def list_conversations(
    q: Annotated[str | None, Query(max_length=128)] = None,
    agent_id: Annotated[str | None, Query(max_length=128)] = None,
    status: str | None = None,
    has_violations: bool | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_db),
) -> dict:
    statement = _conversation_query()
    violation_count = func.coalesce(
        select(func.count(SafetyViolation.id))
        .where(SafetyViolation.job_id == ProcessingJob.id)
        .scalar_subquery(),
        0,
    )
    if q:
        term = f"%{q.strip()}%"
        statement = statement.where(
            Conversation.id.like(term) | Conversation.idempotency_key.like(term)
        )
    if agent_id:
        statement = statement.where(
            Conversation.transcript["metadata"]["agent_id"].as_string() == agent_id
        )
    if date_from:
        statement = statement.where(func.date(Conversation.received_at) >= date_from)
    if date_to:
        statement = statement.where(func.date(Conversation.received_at) <= date_to)
    if status:
        try:
            statement = statement.where(ProcessingJob.status == JobStatus(status.upper()))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Unknown job status") from exc
    if has_violations is True:
        statement = statement.where(violation_count > 0)
    elif has_violations is False:
        statement = statement.where(violation_count == 0)

    total = session.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    rows = session.execute(
        statement.order_by(Conversation.received_at.desc()).offset(_page(page, page_size)[0]).limit(page_size)
    ).all()
    return {
        "items": [_conversation_summary(conversation, job, count) for conversation, job, count in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, session: Session = Depends(get_db)) -> dict:
    conversation = session.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    job = session.scalar(select(ProcessingJob).where(ProcessingJob.conversation_id == conversation_id))
    if job is None:
        raise HTTPException(status_code=500, detail="Conversation has no processing job")
    summary = session.scalar(
        select(func.count(SafetyViolation.id)).where(SafetyViolation.job_id == job.id)
    ) or 0
    violations = session.scalars(
        select(SafetyViolation).where(SafetyViolation.job_id == job.id).order_by(SafetyViolation.detected_at)
    ).all()
    invariants = session.scalars(
        select(InvariantResult).where(InvariantResult.job_id == job.id).order_by(InvariantResult.invariant_name)
    ).all()
    audit = session.scalar(select(AuditRecord).where(AuditRecord.job_id == job.id))
    return {
        **_conversation_summary(conversation, job, summary),
        "transcript": conversation.transcript,
        "job": _job_summary(job),
        "policy_snapshot": job.policy_snapshot,
        "violations": [
            {
                "id": violation.id,
                "policy_name": violation.policy_name,
                "policy_version": violation.policy_version,
                "rule_code": violation.rule_code,
                "severity": violation.severity,
                "details": violation.details,
                "detected_at": _iso(violation.detected_at),
            }
            for violation in violations
        ],
        "invariants": [
            {
                "name": result.invariant_name,
                "passed": result.passed,
                "details": result.details,
                "checked_at": _iso(result.checked_at),
            }
            for result in invariants
        ],
        "audit": (
            {
                "id": audit.id,
                "event_type": audit.event_type,
                "content_hash": audit.content_hash,
                "integrity_valid": verify_payload_hash(audit.payload, audit.content_hash),
                "created_at": _iso(audit.created_at),
            }
            if audit
            else None
        ),
    }


@router.get("/jobs")
def list_jobs(
    status: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_db),
) -> dict:
    statement = select(ProcessingJob)
    if status:
        try:
            statement = statement.where(ProcessingJob.status == JobStatus(status.upper()))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Unknown job status") from exc
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    jobs = session.scalars(
        statement.order_by(ProcessingJob.created_at.desc()).offset(_page(page, page_size)[0]).limit(page_size)
    ).all()
    return {"items": [_job_summary(job) for job in jobs], "total": total, "page": page, "page_size": page_size}


@router.get("/policies")
def list_policies(
    name: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    session: Session = Depends(get_db),
) -> dict:
    statement = select(SafetyPolicy)
    if name:
        statement = statement.where(SafetyPolicy.name == name)
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    policies = session.scalars(
        statement.order_by(SafetyPolicy.name, SafetyPolicy.version.desc())
        .offset(_page(page, page_size)[0])
        .limit(page_size)
    ).all()
    return {
        "items": [
            {
                "id": policy.id,
                "name": policy.name,
                "version": policy.version,
                "rules": policy.rules,
                "active": policy.active,
                "created_at": _iso(policy.created_at),
            }
            for policy in policies
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.patch("/policies/{policy_id}/status")
def set_policy_status(
    policy_id: str,
    payload: PolicyStatusInput,
    session: Session = Depends(get_db),
) -> dict:
    policy = session.get(SafetyPolicy, policy_id)
    if policy is None:
        raise HTTPException(status_code=404, detail="Policy version not found")
    if payload.active:
        session.execute(
            update(SafetyPolicy)
            .where(SafetyPolicy.name == policy.name, SafetyPolicy.id != policy.id)
            .values(active=False)
        )
    policy.active = payload.active
    session.commit()
    return {"id": policy.id, "name": policy.name, "version": policy.version, "active": policy.active}


@router.get("/violations")
def list_violations(
    severity: str | None = None,
    policy_name: str | None = None,
    agent_id: Annotated[str | None, Query(max_length=128)] = None,
    reviewed: bool | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: Annotated[str | None, Query(max_length=128)] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_db),
) -> dict:
    statement = (
        select(SafetyViolation, ProcessingJob, Conversation)
        .join(ProcessingJob, ProcessingJob.id == SafetyViolation.job_id)
        .join(Conversation, Conversation.id == ProcessingJob.conversation_id)
    )
    if severity:
        statement = statement.where(func.lower(SafetyViolation.severity) == severity.lower())
    if policy_name:
        statement = statement.where(SafetyViolation.policy_name == policy_name)
    if agent_id:
        statement = statement.where(
            Conversation.transcript["metadata"]["agent_id"].as_string() == agent_id
        )
    if date_from:
        statement = statement.where(func.date(SafetyViolation.detected_at) >= date_from)
    if date_to:
        statement = statement.where(func.date(SafetyViolation.detected_at) <= date_to)
    reviewed_exists = (
        select(ViolationReviewEvent.id)
        .where(ViolationReviewEvent.violation_id == SafetyViolation.id)
        .exists()
    )
    if reviewed is True:
        statement = statement.where(reviewed_exists)
    elif reviewed is False:
        statement = statement.where(~reviewed_exists)
    if q:
        term = f"%{q.strip()}%"
        statement = statement.where(
            SafetyViolation.rule_code.like(term)
            | SafetyViolation.policy_name.like(term)
            | ProcessingJob.conversation_id.like(term)
        )
    total = session.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    rows = session.execute(
        statement.order_by(SafetyViolation.detected_at.desc()).offset(_page(page, page_size)[0]).limit(page_size)
    ).all()
    violation_ids = [violation.id for violation, _, _ in rows]
    review_events = session.scalars(
        select(ViolationReviewEvent)
        .where(ViolationReviewEvent.violation_id.in_(violation_ids))
        .order_by(ViolationReviewEvent.created_at.desc())
    ).all() if violation_ids else []
    latest_review: dict[str, ViolationReviewEvent] = {}
    for event in review_events:
        latest_review.setdefault(event.violation_id, event)

    items = []
    for violation, job, conversation in rows:
        turns = conversation.transcript.get("turns", [])
        turn_index = violation.details.get("turn_index")
        excerpt = turns[turn_index].get("text") if isinstance(turn_index, int) and 0 <= turn_index < len(turns) else None
        review = latest_review.get(violation.id)
        items.append(
            {
                "id": violation.id,
                "conversation_id": conversation.id,
                "agent_id": conversation.transcript.get("metadata", {}).get("agent_id"),
                "job_id": job.id,
                "policy_name": violation.policy_name,
                "policy_version": violation.policy_version,
                "rule_code": violation.rule_code,
                "severity": violation.severity,
                "category": violation.details.get("category", "unspecified"),
                "details": violation.details,
                "excerpt": excerpt,
                "detected_at": _iso(violation.detected_at),
                "review": (
                    {"action": review.action, "reviewer": review.reviewer, "comment": review.comment, "created_at": _iso(review.created_at)}
                    if review
                    else None
                ),
            }
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/violations/{violation_id}/review", status_code=201)
def review_violation(
    violation_id: str,
    payload: ViolationReviewInput,
    session: Session = Depends(get_db),
) -> dict:
    if session.get(SafetyViolation, violation_id) is None:
        raise HTTPException(status_code=404, detail="Violation not found")
    event = ViolationReviewEvent(
        violation_id=violation_id,
        action=payload.action,
        reviewer=payload.reviewer,
        comment=payload.comment,
    )
    session.add(event)
    session.commit()
    session.refresh(event)
    return {
        "id": event.id,
        "violation_id": event.violation_id,
        "action": event.action,
        "reviewer": event.reviewer,
        "comment": event.comment,
        "created_at": _iso(event.created_at),
    }


@router.get("/audit-logs")
def list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    session: Session = Depends(get_db),
) -> dict:
    audits = session.scalars(
        select(AuditRecord).order_by(AuditRecord.created_at.desc()).limit(page * page_size)
    ).all()
    reviews = session.scalars(
        select(ViolationReviewEvent).order_by(ViolationReviewEvent.created_at.desc()).limit(page * page_size)
    ).all()
    items = [
        {
            "id": item.id,
            "type": item.event_type,
            "job_id": item.job_id,
            "created_at": _iso(item.created_at),
            "content_hash": item.content_hash,
            "integrity_valid": verify_payload_hash(item.payload, item.content_hash),
        }
        for item in audits
    ] + [
        {
            "id": item.id,
            "type": f"violation_{item.action}",
            "violation_id": item.violation_id,
            "reviewer": item.reviewer,
            "comment": item.comment,
            "created_at": _iso(item.created_at),
            "integrity_valid": True,
        }
        for item in reviews
    ]
    items.sort(key=lambda item: item["created_at"] or "", reverse=True)
    total = (session.scalar(select(func.count()).select_from(AuditRecord)) or 0) + (
        session.scalar(select(func.count()).select_from(ViolationReviewEvent)) or 0
    )
    offset, limit = _page(page, page_size)
    return {"items": items[offset : offset + limit], "total": total, "page": page, "page_size": page_size}


@router.get("/analytics/overview")
def analytics_overview(session: Session = Depends(get_db)) -> dict:
    counts = {
        (status.value if isinstance(status, JobStatus) else str(status)): count
        for status, count in session.execute(
            select(ProcessingJob.status, func.count()).group_by(ProcessingJob.status)
        ).all()
    }
    completed = counts.get(JobStatus.COMPLETED.value, 0)
    failed = counts.get(JobStatus.FAILED.value, 0)
    processing = counts.get(JobStatus.PROCESSING.value, 0)
    total_violations = session.scalar(select(func.count()).select_from(SafetyViolation)) or 0
    critical = session.scalar(
        select(func.count()).select_from(SafetyViolation).where(func.lower(SafetyViolation.severity) == "critical")
    ) or 0
    jobs_with_violations = select(SafetyViolation.job_id).distinct().subquery()
    unsafe_completed = session.scalar(
        select(func.count()).select_from(ProcessingJob).where(
            ProcessingJob.status == JobStatus.COMPLETED,
            ProcessingJob.id.in_(select(jobs_with_violations.c.job_id)),
        )
    ) or 0
    safe_completed = max(0, completed - unsafe_completed)
    recent_jobs = session.execute(
        select(ProcessingJob.created_at, ProcessingJob.updated_at)
        .where(ProcessingJob.status == JobStatus.COMPLETED)
        .order_by(ProcessingJob.updated_at.desc())
        .limit(1_000)
    ).all()
    durations = []
    for created_at, updated_at in recent_jobs:
        try:
            durations.append(max(0.0, (updated_at - created_at).total_seconds()))
        except TypeError:
            durations.append(max(0.0, (updated_at.replace(tzinfo=None) - created_at.replace(tzinfo=None)).total_seconds()))

    end_date = datetime.now(timezone.utc).date()
    start_date = end_date - timedelta(days=13)
    volume = session.execute(
        select(func.date(Conversation.received_at), func.count())
        .where(func.date(Conversation.received_at) >= start_date)
        .group_by(func.date(Conversation.received_at))
        .order_by(func.date(Conversation.received_at))
    ).all()
    volume_by_day = {str(day): count for day, count in volume}
    trend = [
        {"date": (start_date + timedelta(days=index)).isoformat(), "conversations": volume_by_day.get((start_date + timedelta(days=index)).isoformat(), 0)}
        for index in range(14)
    ]
    success_rate = round(completed / max(1, completed + failed) * 100, 1) if completed + failed else 0.0
    compliance = round(safe_completed / completed * 100, 1) if completed else 0.0
    return {
        "total_conversations": session.scalar(select(func.count()).select_from(Conversation)) or 0,
        "processed_conversations": completed,
        "processing_jobs": processing,
        "total_violations": total_violations,
        "open_violations": _open_violation_count(session),
        "critical_violations": critical,
        "failed_jobs": failed,
        "average_latency_seconds": round(sum(durations) / len(durations), 3) if durations else None,
        "compliance_percent": compliance,
        "success_percent": success_rate,
        "conversation_volume": trend,
    }


@router.get("/analytics/violations")
def analytics_violations(session: Session = Depends(get_db)) -> dict:
    severities = session.execute(
        select(SafetyViolation.severity, func.count())
        .group_by(SafetyViolation.severity)
        .order_by(SafetyViolation.severity)
    ).all()
    categories = session.execute(
        select(
            func.coalesce(SafetyViolation.details["category"].as_string(), "unspecified"),
            func.count(),
        )
        .group_by(func.coalesce(SafetyViolation.details["category"].as_string(), "unspecified"))
        .order_by(func.count().desc())
    ).all()
    return {
        "by_severity": [{"name": str(name), "value": count} for name, count in severities],
        "by_category": [{"name": str(name), "value": count} for name, count in categories],
    }


@router.get("/monitoring/status")
def monitoring_status(session: Session = Depends(get_db)) -> dict:
    database_ok = True
    try:
        session.execute(select(1))
    except Exception:
        database_ok = False
    redis_ok = False
    try:
        redis_ok = bool(Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1).ping())
    except Exception:
        pass
    workers: list[str] = []
    try:
        replies = celery_app.control.inspect(timeout=1).ping() or {}
        workers = sorted(replies)
    except Exception:
        pass
    jobs = {
        (status.value if isinstance(status, JobStatus) else str(status)): count
        for status, count in session.execute(
            select(ProcessingJob.status, func.count()).group_by(ProcessingJob.status)
        ).all()
    }
    pending = session.scalar(
        select(func.count()).select_from(OutboxEvent).where(OutboxEvent.status == OutboxStatus.PENDING)
    ) or 0
    return {
        "database": "healthy" if database_ok else "unavailable",
        "redis": "healthy" if redis_ok else "unavailable",
        "workers": workers,
        "worker_count": len(workers),
        "open_violations": _open_violation_count(session),
        "jobs_by_status": jobs,
        "outbox_pending": pending,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
