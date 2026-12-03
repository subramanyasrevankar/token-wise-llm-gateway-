"""Repository helpers for Budget and BudgetEvent persistence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.budget import Budget, BudgetEvent


def compute_period_bounds(period_type: str, now: datetime | None = None) -> tuple[datetime, datetime]:
    """Compute UTC [period_start, period_end) for daily or monthly budgets."""

    ref = now or datetime.now(timezone.utc)
    if period_type == "daily":
        start = ref.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1)

    start = ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return start, end


def create_budget(
    db: Session,
    *,
    name: str,
    scope_type: str,
    scope_id: str,
    period_type: str,
    limit_amount: Decimal,
    warning_threshold_pct: float = 80.0,
    restriction_threshold_pct: float = 95.0,
    hard_limit_pct: float = 100.0,
    enforcement_mode: str = "hard",
    restrict_expensive_models: bool = True,
    restricted_tiers: list[str] | None = None,
    is_active: bool = True,
) -> Budget:
    """Create and persist a new Budget."""

    period_start, period_end = compute_period_bounds(period_type)
    budget = Budget(
        name=name,
        scope_type=scope_type,
        scope_id=scope_id,
        period_type=period_type,
        limit_amount=limit_amount,
        warning_threshold_pct=warning_threshold_pct,
        restriction_threshold_pct=restriction_threshold_pct,
        hard_limit_pct=hard_limit_pct,
        enforcement_mode=enforcement_mode,
        restrict_expensive_models=restrict_expensive_models,
        restricted_tiers=restricted_tiers if restricted_tiers is not None else ["flagship"],
        period_start=period_start,
        period_end=period_end,
        is_active=is_active,
    )
    db.add(budget)
    db.commit()
    db.refresh(budget)
    return budget


def list_budgets(
    db: Session,
    *,
    scope_type: str | None = None,
    scope_id: str | None = None,
) -> list[Budget]:
    """List budgets optionally filtered by scope."""

    query = db.query(Budget)
    if scope_type:
        query = query.filter(Budget.scope_type == scope_type)
    if scope_id:
        query = query.filter(Budget.scope_id == scope_id)
    return query.order_by(Budget.id.asc()).all()


def get_budget(db: Session, budget_id: int) -> Budget | None:
    """Fetch a single budget by primary key."""

    return db.get(Budget, budget_id)


def find_matching_budgets_for_update(
    db: Session,
    *,
    scopes: list[tuple[str, str]],
) -> list[Budget]:
    """Fetch active budgets matching any (scope_type, scope_id) pair with row-level lock when supported."""

    if not scopes:
        return []

    conditions = [
        (Budget.scope_type == s_type) & (Budget.scope_id == s_id)
        for s_type, s_id in scopes
    ]
    query = (
        db.query(Budget)
        .filter(Budget.is_active.is_(True), or_(*conditions))
        .order_by(Budget.id.asc())
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        query = query.with_for_update()
    return query.all()


def create_budget_event(
    db: Session,
    *,
    budget_id: int,
    event_type: str,
    estimated_cost: Decimal = Decimal("0.000000"),
    actual_cost: Decimal = Decimal("0.000000"),
    usage_percentage: float = 0.0,
    detail: str = "",
    request_id: str | None = None,
) -> BudgetEvent:
    """Append a BudgetEvent audit record."""

    event = BudgetEvent(
        budget_id=budget_id,
        request_id=request_id,
        event_type=event_type,
        estimated_cost=estimated_cost,
        actual_cost=actual_cost,
        usage_percentage=usage_percentage,
        detail=detail,
    )
    db.add(event)
    db.flush()
    return event


def list_budget_events(db: Session, *, budget_id: int, limit: int = 50) -> list[BudgetEvent]:
    """Return recent events for a budget."""

    return (
        db.query(BudgetEvent)
        .filter(BudgetEvent.budget_id == budget_id)
        .order_by(BudgetEvent.created_at.desc(), BudgetEvent.id.desc())
        .limit(limit)
        .all()
    )
