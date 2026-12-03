"""Async gateway task execution logic and Celery task entrypoint."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.db.database import get_session_factory
from app.gateway.schemas import GatewayChatRequest
from app.gateway.service import GatewayService
from app.models.async_task import AsyncTask
from app.providers.registry import ProviderRegistry
from app.tasks.celery_app import celery_app


def execute_async_gateway_task(
    db: Session,
    *,
    task_id: str,
    registry: ProviderRegistry | None = None,
) -> AsyncTask | None:
    """Execute a queued AsyncTask synchronously within a DB session."""

    task = db.query(AsyncTask).filter(AsyncTask.task_id == task_id).first()
    if task is None:
        return None

    if task.status == "cancelled":
        return task

    task.status = "running"
    task.started_at = datetime.now(timezone.utc)
    db.commit()

    settings = get_settings()
    service = GatewayService(settings=settings, db=db, registry=registry)

    try:
        req = GatewayChatRequest(**task.request_payload)
        res = service.process_chat(req)
        task.status = "completed"
        task.result_payload = res.model_dump(mode="json")
        task.error_message = None
        task.completed_at = datetime.now(timezone.utc)
    except Exception as exc:
        task.status = "failed"
        task.error_message = str(exc)
        task.completed_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(task)
    return task


@celery_app.task(bind=True, name="gateway.execute_chat")
def run_gateway_chat_task(self, task_id: str) -> str:
    """Celery worker task executing an AsyncTask by task_id."""

    session = get_session_factory()()
    try:
        task = execute_async_gateway_task(session, task_id=task_id)
        return task.status if task is not None else "missing"
    finally:
        session.close()
