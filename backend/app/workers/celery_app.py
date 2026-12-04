from celery import Celery
from celery.signals import worker_process_init

from backend.app.core.config import get_settings

settings = get_settings()

celery_app = Celery("maacs", broker=settings.celery_broker_url, backend=settings.celery_result_backend, include=["backend.app.workers.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_track_started=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    result_expires=86400,
    broker_connection_retry_on_startup=True,
    task_routes={"maacs.analyze_scan": {"queue": "analysis"}},
)


@worker_process_init.connect
def _init_worker(**_):
    from backend.app.db.init_db import init_database

    init_database()
    if settings.preload_models:
        from ai_engine.registry import ModelRegistry

        ModelRegistry.get().warmup()
