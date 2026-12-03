"""FastAPI routes for asynchronous LLM gateway task processing."""

from __future__ import annotations

from datetime import datetime
from typing import Callable
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.db.database import get_db
from app.gateway.schemas import GatewayChatRequest
from app.models.async_task import AsyncTask
from app.tasks.worker import execute_async_gateway_task, run_gateway_chat_task

router = APIRouter(prefix="/api/v1/gateway/tasks", tags=["Async Tasks"])


class AsyncTaskSubmitRequest(BaseModel):
    """Request payload to submit an asynchronous gateway task."""

    request: GatewayChatRequest
    priority: int = Field(default=5, ge=1, le=10)
    max_retries: int = Field(default=2, ge=0, le=5)
    timeout_seconds: float = Field(default=120.0, gt=0.0, le=3600.0)


class AsyncTaskStatusResponse(BaseModel):
    """Task status and metadata payload."""

    model_config = ConfigDict(from_attributes=True)

    task_id: str
    tenant_id: str
    status: str
    priority: int
    retry_count: int
    max_retries: int
    celery_task_id: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class AsyncTaskListResponse(BaseModel):
    """List of async tasks."""

    tasks: list[AsyncTaskStatusResponse]


class AsyncTaskResultResponse(BaseModel):
    """Completed async task result payload."""

    task_id: str
    status: str
    result: dict


def default_task_dispatcher(
    *,
    task_id: str,
    priority: int,
    background_tasks: BackgroundTasks,
    db: Session,
) -> str | None:
    """Dispatch task to Celery when a Redis/Celery broker is configured, else BackgroundTasks."""

    settings = get_settings()
    if settings.celery_broker_url.strip() or settings.redis_url.strip():
        queue = "high_priority" if priority >= 8 else "default"
        async_res = run_gateway_chat_task.apply_async(args=[task_id], queue=queue)
        return str(async_res.id)

    background_tasks.add_task(execute_async_gateway_task, db, task_id=task_id)
    return None


def get_task_dispatcher() -> Callable[..., str | None]:
    return default_task_dispatcher


@router.post("", response_model=AsyncTaskStatusResponse, status_code=status.HTTP_202_ACCEPTED)
def submit_async_task(
    payload: AsyncTaskSubmitRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    dispatcher: Callable[..., str | None] = Depends(get_task_dispatcher),
) -> AsyncTaskStatusResponse:
    """Submit a gateway chat request for asynchronous execution."""

    task_id = str(uuid4())
    tenant_id = (payload.request.tenant_id or "default").strip() or "default"

    task = AsyncTask(
        task_id=task_id,
        tenant_id=tenant_id,
        status="queued",
        priority=payload.priority,
        request_payload=payload.request.model_dump(mode="json"),
        max_retries=payload.max_retries,
        timeout_seconds=payload.timeout_seconds,
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    celery_id = dispatcher(
        task_id=task_id,
        priority=payload.priority,
        background_tasks=background_tasks,
        db=db,
    )
    if celery_id:
        task.celery_task_id = celery_id
        db.commit()
        db.refresh(task)

    return AsyncTaskStatusResponse.model_validate(task)


@router.get("", response_model=AsyncTaskListResponse)
def list_async_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    tenant_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> AsyncTaskListResponse:
    """List recent asynchronous gateway tasks."""

    query = db.query(AsyncTask)
    if status_filter:
        query = query.filter(AsyncTask.status == status_filter)
    if tenant_id:
        query = query.filter(AsyncTask.tenant_id == tenant_id)
    rows = query.order_by(AsyncTask.created_at.desc(), AsyncTask.id.desc()).limit(limit).all()
    return AsyncTaskListResponse(tasks=[AsyncTaskStatusResponse.model_validate(r) for r in rows])


@router.get("/{task_id}", response_model=AsyncTaskStatusResponse)
def get_async_task_status(task_id: str, db: Session = Depends(get_db)) -> AsyncTaskStatusResponse:
    """Retrieve the current status of an async task."""

    task = db.query(AsyncTask).filter(AsyncTask.task_id == task_id).first()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    return AsyncTaskStatusResponse.model_validate(task)


@router.get("/{task_id}/result", response_model=AsyncTaskResultResponse)
def get_async_task_result(task_id: str, db: Session = Depends(get_db)) -> AsyncTaskResultResponse:
    """Retrieve the result of a completed async task."""

    task = db.query(AsyncTask).filter(AsyncTask.task_id == task_id).first()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    if task.status != "completed" or task.result_payload is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task is in '{task.status}' state and does not have a completed result.",
        )
    return AsyncTaskResultResponse(task_id=task.task_id, status=task.status, result=task.result_payload)


@router.post("/{task_id}/retry", response_model=AsyncTaskStatusResponse)
def retry_async_task(
    task_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    dispatcher: Callable[..., str | None] = Depends(get_task_dispatcher),
) -> AsyncTaskStatusResponse:
    """Retry a failed async task if retry budget remains."""

    task = db.query(AsyncTask).filter(AsyncTask.task_id == task_id).first()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    if task.status != "failed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only 'failed' tasks can be retried (current status='{task.status}').",
        )
    if task.retry_count >= task.max_retries:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Task has exhausted max_retries.",
        )

    task.retry_count += 1
    task.status = "queued"
    task.error_message = None
    task.completed_at = None
    db.commit()
    db.refresh(task)

    celery_id = dispatcher(
        task_id=task.task_id,
        priority=task.priority,
        background_tasks=background_tasks,
        db=db,
    )
    if celery_id:
        task.celery_task_id = celery_id
        db.commit()
        db.refresh(task)

    return AsyncTaskStatusResponse.model_validate(task)


@router.post("/{task_id}/cancel", response_model=AsyncTaskStatusResponse)
def cancel_async_task(task_id: str, db: Session = Depends(get_db)) -> AsyncTaskStatusResponse:
    """Safely cancel a queued async task before execution starts."""

    task = db.query(AsyncTask).filter(AsyncTask.task_id == task_id).first()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    if task.status != "queued":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel task in '{task.status}' state.",
        )
    task.status = "cancelled"
    db.commit()
    db.refresh(task)
    return AsyncTaskStatusResponse.model_validate(task)
