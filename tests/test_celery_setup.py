import redis
from kombu.transport.redis import Channel

from src.core.config import settings
from src.worker.celery_app import celery_app
from src.worker.tasks import process_job_task


def test_celery_task_is_registered_with_reliable_acknowledgement() -> None:
    assert celery_app.conf.broker_url == settings.redis_url
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert process_job_task.name == "src.worker.tasks.process_job"


def test_kombu_redis_transport_accepts_the_pinned_redis_client() -> None:
    channel = object.__new__(Channel)
    channel.global_keyprefix = None
    assert channel._get_client() is redis.Redis
