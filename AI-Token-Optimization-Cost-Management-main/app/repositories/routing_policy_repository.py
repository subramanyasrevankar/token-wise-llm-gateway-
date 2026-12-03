"""Repository helpers for RoutingPolicy CRUD and lookup."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.routing_policy import RoutingPolicy


def list_routing_policies(db: Session, *, active_only: bool = False) -> list[RoutingPolicy]:
    """Return routing policies ordered by priority ascending."""

    query = db.query(RoutingPolicy)
    if active_only:
        query = query.filter(RoutingPolicy.is_active.is_(True))
    return query.order_by(RoutingPolicy.priority.asc(), RoutingPolicy.id.asc()).all()


def get_matching_routing_policy(db: Session, *, task_category: str) -> RoutingPolicy | None:
    """Return the highest-priority active policy matching task_category or '*'."""

    policies = list_routing_policies(db, active_only=True)
    for policy in policies:
        if policy.task_category == task_category:
            return policy
    for policy in policies:
        if policy.task_category == "*":
            return policy
    return None


def create_routing_policy(
    db: Session,
    *,
    name: str,
    task_category: str = "*",
    strategy: str = "balanced",
    preferred_models: list[str] | None = None,
    fallback_models: list[str] | None = None,
    max_cost_per_request: Decimal | None = None,
    max_latency_ms: float | None = None,
    min_quality_tier: str = "economy",
    priority: int = 100,
    is_active: bool = True,
) -> RoutingPolicy:
    """Create and persist a new RoutingPolicy."""

    policy = RoutingPolicy(
        name=name,
        task_category=task_category,
        strategy=strategy,
        preferred_models=preferred_models or [],
        fallback_models=fallback_models or [],
        max_cost_per_request=max_cost_per_request,
        max_latency_ms=max_latency_ms,
        min_quality_tier=min_quality_tier,
        priority=priority,
        is_active=is_active,
    )
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return policy
