"""Celery application: data export, account purge, operation pruning, weekly maintenance."""

from celery import Celery
from celery.schedules import crontab

from app.config import get_settings

settings = get_settings()
celery_app = Celery(
    "forge", broker=settings.redis_url, backend=settings.redis_url, include=["app.workers.tasks"]
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    task_acks_late=True,
    worker_hijack_root_logger=False,
    task_always_eager=settings.celery_eager,
    task_eager_propagates=True,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 2},
    beat_schedule={
        "purge-deleted-accounts": {
            "task": "forge.purge_deleted_accounts",
            "schedule": crontab(hour=3, minute=15),
        },
        "prune-client-operations": {
            "task": "forge.prune_client_operations",
            "schedule": crontab(hour=3, minute=45),
        },
        "weekly-maintenance": {
            "task": "forge.weekly_maintenance",
            "schedule": crontab(hour=4, minute=30, day_of_week=1),
        },
    },
)
