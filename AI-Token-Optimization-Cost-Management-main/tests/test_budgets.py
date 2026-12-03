"""Unit and integration tests for Phase 5 AI FinOps Budget Engine."""

from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.budgets.engine import BudgetEngine
from app.repositories.budget_repository import create_budget


def test_budget_thresholds_restriction_and_hard_block_via_gateway(
    client: TestClient,
    db_session: Session,
) -> None:
    # Create a tenant budget with $1.00 limit, 50% warning, 80% restriction, 100% hard block
    create_res = client.post(
        "/api/v1/budgets",
        json={
            "name": "acme-monthly",
            "scope_type": "tenant",
            "scope_id": "acme",
            "period_type": "monthly",
            "limit_amount": "1.000000",
            "warning_threshold_pct": 50.0,
            "restriction_threshold_pct": 80.0,
            "hard_limit_pct": 100.0,
            "enforcement_mode": "hard",
            "restrict_expensive_models": True,
        },
    )
    assert create_res.status_code == 201
    budget_id = create_res.json()["id"]

    # Pre-seed used_amount to $0.85 (85% -> triggers restriction threshold!)
    from app.repositories.budget_repository import get_budget

    budget = get_budget(db_session, budget_id)
    assert budget is not None
    budget.used_amount = Decimal("0.850000")
    db_session.commit()

    # Request a quality_first / flagship task -> budget engine restricts to economy model!
    chat_res = client.post(
        "/api/v1/gateway/chat",
        json={
            "prompt": "Implement a Python algorithm and compare architecture tradeoffs.",
            "tenant_id": "acme",
            "routing_strategy": "quality_first",
            "use_cache": False,
        },
    )
    assert chat_res.status_code == 200
    body = chat_res.json()
    assert body["model"] == "gemini-flash-lite-latest"
    assert body["budget"]["checked"] is True
    assert body["budget"]["model_restricted"] is True
    assert len(body["budget"]["warnings"]) >= 1

    # Now push used_amount to $1.00 (100% -> hard block -> HTTP 402)
    db_session.refresh(budget)
    budget.used_amount = Decimal("1.000000")
    db_session.commit()

    blocked_res = client.post(
        "/api/v1/gateway/chat",
        json={
            "prompt": "What is Docker?",
            "tenant_id": "acme",
            "use_cache": False,
        },
    )
    assert blocked_res.status_code == 402

    # Check budget history recorded restricted, recorded, and blocked events
    hist_res = client.get(f"/api/v1/budgets/{budget_id}/history")
    assert hist_res.status_code == 200
    event_types = {e["event_type"] for e in hist_res.json()["events"]}
    assert {"restricted", "recorded", "blocked"}.issubset(event_types)

    # Reset budget and verify usage drops to 0
    reset_res = client.post(f"/api/v1/budgets/{budget_id}/reset")
    assert reset_res.status_code == 200
    assert Decimal(reset_res.json()["used_amount"]) == Decimal("0.000000")


def test_budget_approval_required_and_forecast(
    client: TestClient,
    db_session: Session,
) -> None:
    budget = create_budget(
        db_session,
        name="proj-approval",
        scope_type="project",
        scope_id="proj-1",
        period_type="daily",
        limit_amount=Decimal("0.500000"),
        enforcement_mode="approval_required",
    )
    budget.used_amount = Decimal("0.500000")
    db_session.commit()

    res = client.post(
        "/api/v1/gateway/chat",
        json={
            "prompt": "Hello",
            "project_id": "proj-1",
            "use_cache": False,
        },
    )
    assert res.status_code == 403

    budgets_res = client.get("/api/v1/budgets", params={"scope_type": "project"})
    assert budgets_res.status_code == 200
    items = budgets_res.json()["budgets"]
    assert len(items) == 1
    assert items[0]["forecast"]["usage_percentage"] == 100.0
    assert Decimal(items[0]["forecast"]["remaining_amount"]) == Decimal("0.000000")


def test_budget_engine_reconciles_to_zero_on_provider_failure(db_session: Session) -> None:
    budget = create_budget(
        db_session,
        name="fail-reconcile",
        scope_type="tenant",
        scope_id="t-fail",
        period_type="monthly",
        limit_amount=Decimal("10.000000"),
    )
    engine = BudgetEngine()
    reservation = engine.check_and_reserve(
        db_session,
        scopes=[("tenant", "t-fail")],
        estimated_cost=Decimal("0.250000"),
        request_id="req-1",
    )
    db_session.refresh(budget)
    assert budget.reserved_amount == Decimal("0.250000")

    engine.reconcile(
        db_session,
        reservation=reservation,
        actual_cost=Decimal("0.000000"),
        request_id="req-1",
    )
    db_session.refresh(budget)
    assert budget.reserved_amount == Decimal("0.000000")
    assert budget.used_amount == Decimal("0.000000")
