"""FastAPI routes for AI FinOps budget management, history, and forecasting."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.budgets.engine import BudgetEngine
from app.db.database import get_db
from app.repositories.budget_repository import (
    create_budget,
    get_budget,
    list_budget_events,
    list_budgets,
)

router = APIRouter(prefix="/api/v1/budgets", tags=["Budgets"])


class BudgetCreateRequest(BaseModel):
    """Payload to create a configurable FinOps budget."""

    name: str = Field(..., min_length=1, max_length=128)
    scope_type: Literal["organization", "tenant", "user", "project", "provider", "model"] = "tenant"
    scope_id: str = Field(default="default", min_length=1, max_length=128)
    period_type: Literal["daily", "monthly"] = "monthly"
    limit_amount: Decimal = Field(..., gt=0)
    warning_threshold_pct: float = Field(default=80.0, ge=0.0, le=100.0)
    restriction_threshold_pct: float = Field(default=95.0, ge=0.0, le=100.0)
    hard_limit_pct: float = Field(default=100.0, ge=1.0, le=200.0)
    enforcement_mode: Literal["hard", "soft", "approval_required"] = "hard"
    restrict_expensive_models: bool = True
    restricted_tiers: list[str] = Field(default_factory=lambda: ["flagship"])
    is_active: bool = True


class BudgetForecastItem(BaseModel):
    """Forecast metrics for a single budget."""

    usage_percentage: float
    remaining_amount: Decimal
    daily_burn_rate: Decimal
    projected_period_spend: Decimal
    projected_overrun: bool


class BudgetItem(BaseModel):
    """Serialized budget with current utilization and forecast."""

    id: int
    name: str
    scope_type: str
    scope_id: str
    period_type: str
    limit_amount: Decimal
    used_amount: Decimal
    reserved_amount: Decimal
    warning_threshold_pct: float
    restriction_threshold_pct: float
    hard_limit_pct: float
    enforcement_mode: str
    restrict_expensive_models: bool
    restricted_tiers: list[str]
    period_start: datetime
    period_end: datetime
    is_active: bool
    forecast: BudgetForecastItem


class BudgetListResponse(BaseModel):
    """Response schema for GET /api/v1/budgets."""

    budgets: list[BudgetItem]


class BudgetEventItem(BaseModel):
    """Serialized budget audit event."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    budget_id: int
    request_id: str | None
    event_type: str
    estimated_cost: Decimal
    actual_cost: Decimal
    usage_percentage: float
    detail: str
    created_at: datetime


class BudgetHistoryResponse(BaseModel):
    """Response schema for GET /api/v1/budgets/{budget_id}/history."""

    budget_id: int
    events: list[BudgetEventItem]


def _serialize_budget(budget, engine: BudgetEngine) -> BudgetItem:
    forecast = engine.compute_forecast(budget)
    return BudgetItem(
        id=budget.id,
        name=budget.name,
        scope_type=budget.scope_type,
        scope_id=budget.scope_id,
        period_type=budget.period_type,
        limit_amount=budget.limit_amount,
        used_amount=budget.used_amount,
        reserved_amount=budget.reserved_amount,
        warning_threshold_pct=budget.warning_threshold_pct,
        restriction_threshold_pct=budget.restriction_threshold_pct,
        hard_limit_pct=budget.hard_limit_pct,
        enforcement_mode=budget.enforcement_mode,
        restrict_expensive_models=budget.restrict_expensive_models,
        restricted_tiers=budget.restricted_tiers,
        period_start=budget.period_start,
        period_end=budget.period_end,
        is_active=budget.is_active,
        forecast=BudgetForecastItem(
            usage_percentage=forecast.usage_percentage,
            remaining_amount=forecast.remaining_amount,
            daily_burn_rate=forecast.daily_burn_rate,
            projected_period_spend=forecast.projected_period_spend,
            projected_overrun=forecast.projected_overrun,
        ),
    )


@router.get("", response_model=BudgetListResponse)
def get_budgets(
    scope_type: str | None = Query(default=None),
    scope_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> BudgetListResponse:
    """List budgets with utilization and burn-rate forecasts."""

    engine = BudgetEngine()
    rows = list_budgets(db, scope_type=scope_type, scope_id=scope_id)
    return BudgetListResponse(budgets=[_serialize_budget(b, engine) for b in rows])


@router.post("", response_model=BudgetItem, status_code=status.HTTP_201_CREATED)
def post_budget(
    payload: BudgetCreateRequest,
    db: Session = Depends(get_db),
) -> BudgetItem:
    """Create a new configurable AI FinOps budget."""

    try:
        budget = create_budget(
            db,
            name=payload.name,
            scope_type=payload.scope_type,
            scope_id=payload.scope_id,
            period_type=payload.period_type,
            limit_amount=payload.limit_amount,
            warning_threshold_pct=payload.warning_threshold_pct,
            restriction_threshold_pct=payload.restriction_threshold_pct,
            hard_limit_pct=payload.hard_limit_pct,
            enforcement_mode=payload.enforcement_mode,
            restrict_expensive_models=payload.restrict_expensive_models,
            restricted_tiers=payload.restricted_tiers,
            is_active=payload.is_active,
        )
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Budget '{payload.name}' already exists.",
        ) from exc

    return _serialize_budget(budget, BudgetEngine())


@router.get("/{budget_id}/history", response_model=BudgetHistoryResponse)
def get_budget_history(
    budget_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> BudgetHistoryResponse:
    """Return audit events for a specific budget."""

    budget = get_budget(db, budget_id)
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found.")
    events = list_budget_events(db, budget_id=budget_id, limit=limit)
    return BudgetHistoryResponse(
        budget_id=budget_id,
        events=[BudgetEventItem.model_validate(e) for e in events],
    )


@router.post("/{budget_id}/reset", response_model=BudgetItem)
def post_reset_budget(
    budget_id: int,
    db: Session = Depends(get_db),
) -> BudgetItem:
    """Reset a budget's current spending and period bounds."""

    budget = get_budget(db, budget_id)
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found.")
    engine = BudgetEngine()
    reset = engine.reset_budget(db, budget=budget)
    return _serialize_budget(reset, engine)
