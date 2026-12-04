"""Transcript ingestion routes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.api.dependencies import get_db
from src.api.schemas import (
    IngestionResponse,
    SafetyPolicyInput,
    TranscriptPayload,
    VoiceCallTranscriptInput,
)
from src.db.models import Conversation, JobStatus, OutboxEvent, ProcessingJob, SafetyPolicy
from src.db.models import AuditRecord, InvariantResult, SafetyViolation
from src.safety.audit import verify_payload_hash
from src.api.voice_webhook import verify_voice_signature
from src.core.config import settings

router = APIRouter(prefix="/api/v1", tags=["conversations"])


@router.post("/policies", status_code=201, tags=["policies"])
def create_policy(payload: SafetyPolicyInput, session: Session = Depends(get_db)) -> dict:
    """Store a versioned policy and make it the sole active version by name."""

    current_max = session.scalar(
        select(func.max(SafetyPolicy.version)).where(SafetyPolicy.name == payload.name)
    )
    if current_max is not None and payload.version <= current_max:
        raise HTTPException(status_code=409, detail="Policy version must increase")

    if payload.active:
        session.execute(
            update(SafetyPolicy)
            .where(SafetyPolicy.name == payload.name, SafetyPolicy.active.is_(True))
            .values(active=False)
        )
    policy = SafetyPolicy(
        name=payload.name,
        version=payload.version,
        rules=[rule.model_dump() for rule in payload.rules],
        active=payload.active,
    )
    session.add(policy)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="Policy version already exists")
    return {
        "id": policy.id,
        "name": policy.name,
        "version": policy.version,
        "rules": policy.rules,
        "active": policy.active,
    }


def _existing_response(session: Session, key: str, transcript: dict) -> IngestionResponse | None:
    conversation = session.scalar(
        select(Conversation).where(Conversation.idempotency_key == key)
    )
    if conversation is None:
        return None
    if conversation.transcript != transcript:
        raise HTTPException(
            status_code=409,
            detail="Idempotency key was already used with a different transcript",
        )
    job = session.scalar(select(ProcessingJob).where(ProcessingJob.conversation_id == conversation.id))
    if job is None:
        # This indicates persisted data violates the atomic-ingestion invariant.
        raise HTTPException(status_code=500, detail="Stored conversation has no processing job")
    return IngestionResponse(
        conversation_id=conversation.id,
        job_id=job.id,
        status=job.status,
        duplicate=True,
    )


def _persist_transcript(
    payload: TranscriptPayload,
    idempotency_key: str,
    session: Session,
    *,
    voice_provider: str | None = None,
    voice_call_id: str | None = None,
) -> IngestionResponse:
    """Persist a transcript and its queue event atomically."""

    transcript = payload.model_dump(mode="json")
    existing = _existing_response(session, idempotency_key, transcript)
    if existing is not None:
        return existing

    conversation = Conversation(
        idempotency_key=idempotency_key,
        transcript=transcript,
        voice_provider=voice_provider,
        voice_call_id=voice_call_id,
    )
    job_id = str(uuid.uuid4())
    job = ProcessingJob(id=job_id, conversation=conversation, status=JobStatus.RECEIVED)
    event = OutboxEvent(
        event_type="transcript.process",
        aggregate_id=job_id,
        payload={"job_id": job_id},
    )
    session.add_all([conversation, job, event])
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        # A concurrent request may have won either uniqueness race.
        existing = _existing_response(session, idempotency_key, transcript)
        if existing is not None:
            return existing
        if voice_provider is not None:
            raise HTTPException(status_code=409, detail="Provider call ID was already received")
        raise

    return IngestionResponse(
        conversation_id=conversation.id,
        job_id=job.id,
        status=job.status,
        duplicate=False,
    )


@router.post("/conversations", response_model=IngestionResponse, status_code=202)
def ingest_transcript(
    payload: TranscriptPayload,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=128),
    session: Session = Depends(get_db),
) -> IngestionResponse:
    return _persist_transcript(payload, idempotency_key, session)

@router.post(
    "/voice-calls/{provider}/transcripts",
    response_model=IngestionResponse,
    status_code=202,
    tags=["voice-calls"],
)
async def ingest_voice_call_transcript(
    provider: Annotated[
        str, Path(min_length=1, max_length=20, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    ],
    payload: VoiceCallTranscriptInput,
    request: Request,
    voice_signature: Annotated[
        str, Header(alias="X-Voice-Signature", min_length=71, max_length=71)
    ],
    session: Session = Depends(get_db),
) -> IngestionResponse:
    """Accept a signed provider webhook containing final transcript turns."""

    secret = settings.voice_webhook_secret
    if not secret:
        raise HTTPException(status_code=503, detail="Voice webhook integration is not configured")
    raw_body = await request.body()
    if not verify_voice_signature(secret, provider, raw_body, voice_signature):
        raise HTTPException(status_code=401, detail="Invalid voice webhook signature")

    transcript = TranscriptPayload(
        turns=payload.turns,
        metadata={
            **payload.metadata,
            "voice_provider": provider,
            "voice_call_id": payload.call_id,
        },
    )
    idempotency_key = f"voice:{provider}:{payload.call_id}"
    return _persist_transcript(
        transcript,
        idempotency_key,
        session,
        voice_provider=provider,
        voice_call_id=payload.call_id,
    )


@router.get("/jobs/{job_id}", tags=["monitoring"])
def get_job(job_id: str, session: Session = Depends(get_db)) -> dict:
    """Return the durable processing and audit outcome for one job."""

    job = session.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Processing job not found")
    violations = session.scalars(
        select(SafetyViolation).where(SafetyViolation.job_id == job_id).order_by(SafetyViolation.detected_at)
    ).all()
    invariants = session.scalars(
        select(InvariantResult)
        .where(InvariantResult.job_id == job_id)
        .order_by(InvariantResult.invariant_name)
    ).all()
    audit = session.scalar(select(AuditRecord).where(AuditRecord.job_id == job_id))
    return {
        "job_id": job.id,
        "conversation_id": job.conversation_id,
        "status": job.status.value,
        "attempt_count": job.attempt_count,
        "policy_snapshot": job.policy_snapshot,
        "last_error": job.last_error,
        "violations": [
            {
                "policy_name": item.policy_name,
                "policy_version": item.policy_version,
                "rule_code": item.rule_code,
                "severity": item.severity,
                "details": item.details,
            }
            for item in violations
        ],
        "invariants": [
            {"name": item.invariant_name, "passed": item.passed, "details": item.details}
            for item in invariants
        ],
        "audit": (
            {
                "event_type": audit.event_type,
                "content_hash": audit.content_hash,
                "integrity_valid": verify_payload_hash(audit.payload, audit.content_hash),
            }
            if audit is not None
            else None
        ),
    }
