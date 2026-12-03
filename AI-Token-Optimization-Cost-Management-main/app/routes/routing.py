"""FastAPI routes for configurable model routing policies."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.repositories.routing_policy_repository import (
    create_routing_policy,
    list_routing_policies,
)

router = APIRouter(prefix="/api/v1/routing", tags=["Routing"])


class RoutingPolicyCreateRequest(BaseModel):
    """Request schema to create a configurable routing policy."""

    name: str = Field(..., min_length=1, max_length=128)
    task_category: str = Field(default="*", max_length=64)
    strategy: Literal["balanced", "cost_optimized", "quality_first", "latency_first"] = "balanced"
    preferred_models: list[str] = Field(default_factory=list)
    fallback_models: list[str] = Field(default_factory=list)
    max_cost_per_request: Decimal | None = Field(default=None, ge=0)
    max_latency_ms: float | None = Field(default=None, gt=0)
    min_quality_tier: Literal["economy", "standard", "flagship"] = "economy"
    priority: int = Field(default=100, ge=1, le=10000)
    is_active: bool = True


class RoutingPolicyItem(BaseModel):
    """Serialized routing policy response item."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    task_category: str
    strategy: str
    preferred_models: list[str]
    fallback_models: list[str]
    max_cost_per_request: Decimal | None
    max_latency_ms: float | None
    min_quality_tier: str
    priority: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class RoutingPolicyListResponse(BaseModel):
    """Response schema for GET /api/v1/routing/policies."""

    policies: list[RoutingPolicyItem]


@router.get("/policies", response_model=RoutingPolicyListResponse)
def get_routing_policies(
    active_only: bool = Query(default=False, description="Filter to active policies only"),
    db: Session = Depends(get_db),
) -> RoutingPolicyListResponse:
    """List configured routing policies ordered by priority."""

    policies = list_routing_policies(db, active_only=active_only)
    return RoutingPolicyListResponse(
        policies=[RoutingPolicyItem.model_validate(p) for p in policies]
    )


@router.post("/policies", response_model=RoutingPolicyItem, status_code=status.HTTP_201_CREATED)
def post_routing_policy(
    payload: RoutingPolicyCreateRequest,
    db: Session = Depends(get_db),
) -> RoutingPolicyItem:
    """Create a new configurable routing policy."""

    try:
        policy = create_routing_policy(
            db,
            name=payload.name,
            task_category=payload.task_category,
            strategy=payload.strategy,
            preferred_models=payload.preferred_models,
            fallback_models=payload.fallback_models,
            max_cost_per_request=payload.max_cost_per_request,
            max_latency_ms=payload.max_latency_ms,
            min_quality_tier=payload.min_quality_tier,
            priority=payload.priority,
            is_active=payload.is_active,
        )
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Routing policy '{payload.name}' already exists.",
        ) from exc

    return RoutingPolicyItem.model_validate(policy)
