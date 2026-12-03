"""FastAPI application entry point."""

from fastapi import Depends, FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Gauge, generate_latest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from src.api.dependencies import get_db
from src.api.dashboard import router as dashboard_router
from src.api.routes import router as api_router
from src.core.config import settings
from src.db.models import JobStatus, OutboxEvent, OutboxStatus, ProcessingJob

app = FastAPI(title="Voice Agent Safety & Invariant Verification", version="0.1.0")
app.include_router(api_router)
app.include_router(dashboard_router)


@app.get("/api/v1/health", tags=["monitoring"])
def health(session: Session = Depends(get_db)) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok", "service": settings.app_name}


@app.get("/api/v1/metrics", tags=["monitoring"])
def metrics(session: Session = Depends(get_db)) -> Response:
    """Expose lightweight database-backed Prometheus gauges."""

    registry = CollectorRegistry()
    jobs = Gauge("yubi_jobs", "Processing jobs by current status", ["status"], registry=registry)
    pending = Gauge("yubi_outbox_pending", "Outbox events awaiting publication", registry=registry)
    counts = session.execute(
        select(ProcessingJob.status, func.count()).group_by(ProcessingJob.status)
    ).all()
    known_statuses = {status.value for status in JobStatus}
    observed = set()
    for status, count in counts:
        label = status.value if isinstance(status, JobStatus) else str(status)
        jobs.labels(status=label).set(count)
        observed.add(label)
    for status in known_statuses - observed:
        jobs.labels(status=status).set(0)
    pending.set(
        session.scalar(
            select(func.count()).select_from(OutboxEvent).where(
                OutboxEvent.status == OutboxStatus.PENDING
            )
        )
        or 0
    )
    return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)
