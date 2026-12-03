"""Atomic AI FinOps budget enforcement, reservation, reconciliation, and forecasting."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.budget import Budget
from app.repositories.budget_repository import (
    compute_period_bounds,
    create_budget_event,
    find_matching_budgets_for_update,
)


class BudgetError(Exception):
    """Base exception for budget enforcement failures."""


class BudgetExceededError(BudgetError):
    """Raised when a hard spending limit blocks the request."""


class BudgetApprovalRequiredError(BudgetError):
    """Raised when a budget requires approval before further spending."""


@dataclass(slots=True)
class BudgetReservation:
    """Tracks reserved budget amounts across matching scopes for a single request."""

    budget_ids: list[int] = field(default_factory=list)
    reserved_amount: Decimal = Decimal("0.000000")
    warnings: list[str] = field(default_factory=list)
    model_restricted: bool = False
    restricted_tiers: set[str] = field(default_factory=set)
    max_utilization_pct: float = 0.0


@dataclass(slots=True, frozen=True)
class BudgetForecast:
    """Burn-rate and end-of-period spending forecast for a budget."""

    usage_percentage: float
    remaining_amount: Decimal
    daily_burn_rate: Decimal
    projected_period_spend: Decimal
    projected_overrun: bool


class BudgetEngine:
    """Enforces multi-level spending policies using atomic DB transactions."""

    def check_and_reserve(
        self,
        db: Session,
        *,
        scopes: list[tuple[str, str]],
        estimated_cost: Decimal,
        request_id: str,
    ) -> BudgetReservation:
        """Check all matching budgets, enforce thresholds, and reserve estimated_cost atomically."""

        budgets = find_matching_budgets_for_update(db, scopes=scopes)
        reservation = BudgetReservation(reserved_amount=estimated_cost)
        if not budgets:
            return reservation

        now = datetime.now(timezone.utc)

        for budget in budgets:
            self._rollover_if_expired(db, budget=budget, now=now)

            limit = Decimal(str(budget.limit_amount))
            used = Decimal(str(budget.used_amount))
            reserved = Decimal(str(budget.reserved_amount))
            projected = used + reserved + estimated_cost

            if limit <= Decimal("0"):
                pct = 100.0
            else:
                pct = float((projected / limit) * Decimal("100"))

            reservation.max_utilization_pct = max(reservation.max_utilization_pct, round(pct, 2))

            if pct >= budget.hard_limit_pct:
                if budget.enforcement_mode == "hard":
                    create_budget_event(
                        db,
                        budget_id=budget.id,
                        request_id=request_id,
                        event_type="blocked",
                        estimated_cost=estimated_cost,
                        usage_percentage=round(pct, 2),
                        detail=(
                            f"Blocked by budget '{budget.name}' "
                            f"({budget.scope_type}:{budget.scope_id}) at {pct:.1f}% "
                            f"(hard limit {budget.hard_limit_pct}%)."
                        ),
                    )
                    db.commit()
                    raise BudgetExceededError(
                        f"Budget '{budget.name}' exceeded ({pct:.1f}% >= {budget.hard_limit_pct}%)."
                    )
                if budget.enforcement_mode == "approval_required":
                    create_budget_event(
                        db,
                        budget_id=budget.id,
                        request_id=request_id,
                        event_type="approval_required",
                        estimated_cost=estimated_cost,
                        usage_percentage=round(pct, 2),
                        detail=f"Approval required for budget '{budget.name}' at {pct:.1f}%.",
                    )
                    db.commit()
                    raise BudgetApprovalRequiredError(
                        f"Budget '{budget.name}' requires approval ({pct:.1f}% >= {budget.hard_limit_pct}%)."
                    )
                reservation.warnings.append(
                    f"Soft limit exceeded on budget '{budget.name}' ({pct:.1f}%)."
                )

            if pct >= budget.restriction_threshold_pct and budget.restrict_expensive_models:
                reservation.model_restricted = True
                reservation.restricted_tiers.update(budget.restricted_tiers or ["flagship"])
                msg = (
                    f"Budget '{budget.name}' reached {pct:.1f}% "
                    f"(>= {budget.restriction_threshold_pct}%); restricting expensive models."
                )
                reservation.warnings.append(msg)
                create_budget_event(
                    db,
                    budget_id=budget.id,
                    request_id=request_id,
                    event_type="restricted",
                    estimated_cost=estimated_cost,
                    usage_percentage=round(pct, 2),
                    detail=msg,
                )
            elif pct >= budget.warning_threshold_pct:
                msg = (
                    f"Budget '{budget.name}' at {pct:.1f}% "
                    f"(warning threshold {budget.warning_threshold_pct}%)."
                )
                reservation.warnings.append(msg)
                create_budget_event(
                    db,
                    budget_id=budget.id,
                    request_id=request_id,
                    event_type="warning",
                    estimated_cost=estimated_cost,
                    usage_percentage=round(pct, 2),
                    detail=msg,
                )

            budget.reserved_amount = reserved + estimated_cost
            reservation.budget_ids.append(budget.id)

        db.commit()
        return reservation

    def reconcile(
        self,
        db: Session,
        *,
        reservation: BudgetReservation,
        actual_cost: Decimal,
        request_id: str,
    ) -> None:
        """Release reserved_amount and record actual_cost on all reserved budgets."""

        if not reservation.budget_ids:
            return

        budgets = (
            db.query(Budget)
            .filter(Budget.id.in_(reservation.budget_ids))
            .order_by(Budget.id.asc())
            .all()
        )
        for budget in budgets:
            used = Decimal(str(budget.used_amount))
            reserved = Decimal(str(budget.reserved_amount))
            budget.reserved_amount = max(reserved - reservation.reserved_amount, Decimal("0.000000"))
            budget.used_amount = used + actual_cost

            limit = Decimal(str(budget.limit_amount))
            pct = float((budget.used_amount / limit) * Decimal("100")) if limit > 0 else 100.0
            create_budget_event(
                db,
                budget_id=budget.id,
                request_id=request_id,
                event_type="recorded",
                estimated_cost=reservation.reserved_amount,
                actual_cost=actual_cost,
                usage_percentage=round(pct, 2),
                detail=f"Reconciled actual_cost=${actual_cost} (estimated=${reservation.reserved_amount}).",
            )

        db.commit()

    def reset_budget(self, db: Session, *, budget: Budget) -> Budget:
        """Reset used_amount/reserved_amount and advance period bounds."""

        period_start, period_end = compute_period_bounds(budget.period_type)
        budget.used_amount = Decimal("0.000000")
        budget.reserved_amount = Decimal("0.000000")
        budget.period_start = period_start
        budget.period_end = period_end
        create_budget_event(
            db,
            budget_id=budget.id,
            event_type="reset",
            usage_percentage=0.0,
            detail="Budget period reset.",
        )
        db.commit()
        db.refresh(budget)
        return budget

    def compute_forecast(self, budget: Budget, now: datetime | None = None) -> BudgetForecast:
        """Calculate utilization, remaining balance, and projected end-of-period spend."""

        ref = now or datetime.now(timezone.utc)
        start = budget.period_start
        end = budget.period_end
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)

        limit = Decimal(str(budget.limit_amount))
        used = Decimal(str(budget.used_amount))
        remaining = max(limit - used, Decimal("0.000000"))
        usage_pct = round(float((used / limit) * Decimal("100")), 2) if limit > 0 else 0.0

        elapsed_days = max((ref - start).total_seconds() / 86400.0, 1.0 / 24.0)
        total_days = max((end - start).total_seconds() / 86400.0, 1.0)

        daily_burn = (used / Decimal(str(elapsed_days))).quantize(Decimal("0.000001"))
        projected = (daily_burn * Decimal(str(total_days))).quantize(Decimal("0.000001"))

        return BudgetForecast(
            usage_percentage=usage_pct,
            remaining_amount=remaining,
            daily_burn_rate=daily_burn,
            projected_period_spend=projected,
            projected_overrun=projected > limit,
        )

    def _rollover_if_expired(self, db: Session, *, budget: Budget, now: datetime) -> None:
        end = budget.period_end
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        if now >= end:
            new_start, new_end = compute_period_bounds(budget.period_type, now=now)
            budget.used_amount = Decimal("0.000000")
            budget.reserved_amount = Decimal("0.000000")
            budget.period_start = new_start
            budget.period_end = new_end
            create_budget_event(
                db,
                budget_id=budget.id,
                event_type="reset",
                usage_percentage=0.0,
                detail="Automatic period rollover.",
            )
