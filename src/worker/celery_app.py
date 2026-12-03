"""Celery application configured to use the Redis broker."""

from celery import Celery

from src.core.config import settings

celery_app = Celery(
    "yubi_safety",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["src.worker.tasks"],
)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
)
