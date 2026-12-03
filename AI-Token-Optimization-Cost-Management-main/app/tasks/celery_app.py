"""Celery application configuration for asynchronous gateway task processing."""

from __future__ import annotations

from celery import Celery

from app.config.settings import get_settings


def create_celery_app() -> Celery:
    """Create and configure the Celery application from settings."""

    settings = get_settings()
    broker_url = settings.celery_broker_url.strip() or settings.redis_url.strip() or "memory://"
    backend_url = settings.celery_result_backend.strip() or settings.redis_url.strip() or "cache+memory://"

    celery_app = Celery(
        "ai_finops_gateway",
        broker=broker_url,
        backend=backend_url,
    )
    celery_app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        task_default_queue="default",
        task_routes={
            "gateway.execute_chat": {"queue": "default"},
        },
    )
    return celery_app


celery_app = create_celery_app()
