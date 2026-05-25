from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "rag_platform",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.tasks.ingestion"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_routes={
        "app.tasks.ingestion.*": {"queue": "ingestion"},
        "app.tasks.*": {"queue": "default"},
    },
    beat_schedule={
        # Cleanup old query logs every day at 3 AM
        "cleanup-old-logs": {
            "task": "app.tasks.ingestion.cleanup_old_logs",
            "schedule": crontab(hour=3, minute=0),
        },
    },
)
