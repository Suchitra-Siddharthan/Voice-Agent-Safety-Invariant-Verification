"""Celery task entry points."""

from src.worker.celery_app import celery_app
from src.worker.processor import JobNotFound, JobNotReady, process_job
from src.db.session import SessionLocal


@celery_app.task(bind=True, name="src.worker.tasks.process_job", max_retries=None)
def process_job_task(self, job_id: str) -> str:
    try:
        return process_job(SessionLocal, job_id)
    except JobNotFound:
        # The outbox and job share a committed transaction; a missing job is permanent.
        return "MISSING"
    except JobNotReady as exc:
        raise self.retry(exc=exc, countdown=exc.retry_after)
    except Exception as exc:
        # Database or broker-adjacent failures must not strand a leased job.
        delay = min(2 ** min(self.request.retries + 1, 6), 60)
        raise self.retry(exc=exc, countdown=delay)
