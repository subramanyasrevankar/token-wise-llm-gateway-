"""Unit and integration tests for Phase 3 intelligent model routing."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.providers.registry import ProviderRegistry
from app.providers.types import ChatMessage
from app.repositories.gateway_request_repository import get_gateway_request_by_request_id
from app.routing.analyzer import HeuristicRequestAnalyzer
from app.routing.router import ModelRouter, RoutingPolicySpec
from tests.conftest import FakeProvider


@pytest.mark.parametrize(
    ("text", "expected_category"),
    [
        ("What is the capital of France?", "simple_qa"),
        ("Summarize the key takeaways from this quarterly report.", "summarization"),
        ("Classify the sentiment of this review: Great product!", "classification"),
        ("Implement a Python function to debug this SQL regex algorithm.", "code_generation"),
        ("Analyze this CSV dataset and compute correlation metrics.", "data_analysis"),
        ("Compare the architecture tradeoffs and evaluate root cause step by step.", "reasoning"),
        ("Write a story and brainstorm a creative marketing slogan.", "creative_generation"),
    ],
)
def test_heuristic_analyzer_categorizes_tasks(text: str, expected_category: str) -> None:
    analyzer = HeuristicRequestAnalyzer()
    analysis = analyzer.analyze([ChatMessage(role="user", content=text)])

    assert analysis.task_category == expected_category
    assert 0.05 <= analysis.complexity_score <= 1.0
    assert "base_complexity" in analysis.signals
    assert analysis.input_tokens > 0
    assert analysis.estimated_output_tokens > 0


def test_heuristic_analyzer_increases_complexity_for_code_blocks_and_length() -> None:
    analyzer = HeuristicRequestAnalyzer()
    simple = analyzer.analyze([ChatMessage(role="user", content="Hi")])
    complex_req = analyzer.analyze(
        [
            ChatMessage(role="system", content="Follow strict rules."),
            ChatMessage(
                role="user",
                content=(
                    "Implement a Python algorithm and compare tradeoffs.\n"
                    "```python\ndef solve(x): return x\n```\n"
                    + ("extra context " * 120)
                ),
            ),
        ]
    )
    assert complex_req.complexity_score > simple.complexity_score


def test_model_router_selects_by_strategy_and_constraints() -> None:
    registry = ProviderRegistry(default_provider="gemini", default_model="gemini-flash-lite-latest")
    registry.register(FakeProvider(configured=True))
    router = ModelRouter(registry=registry)

    # Cost-optimized on simple Q&A selects economy model
    cheap_decision = router.route(
        messages=[ChatMessage(role="user", content="What is Docker?")],
        policy=RoutingPolicySpec(name="cheap", strategy="cost_optimized"),
    )
    assert cheap_decision.model == "gemini-flash-lite-latest"
    assert cheap_decision.task_category == "simple_qa"
    assert "cost_optimized" in cheap_decision.routing_reason

    # Quality-first selects flagship model
    quality_decision = router.route(
        messages=[ChatMessage(role="user", content="What is Docker?")],
        policy=RoutingPolicySpec(name="best", strategy="quality_first"),
    )
    assert quality_decision.model == "gemini-2.5-pro"
    assert len(quality_decision.alternatives) >= 1


def test_routing_policies_api_and_gateway_integration(
    client: TestClient,
    db_session: Session,
) -> None:
    # Create a policy for code_generation preferring gemini-2.5-pro
    create_res = client.post(
        "/api/v1/routing/policies",
        json={
            "name": "code-flagship",
            "task_category": "code_generation",
            "strategy": "quality_first",
            "preferred_models": ["gemini-2.5-pro"],
            "min_quality_tier": "flagship",
            "priority": 10,
        },
    )
    assert create_res.status_code == 201
    assert create_res.json()["name"] == "code-flagship"

    # Duplicate name returns 409
    dup_res = client.post(
        "/api/v1/routing/policies",
        json={"name": "code-flagship"},
    )
    assert dup_res.status_code == 409

    # List policies
    list_res = client.get("/api/v1/routing/policies")
    assert list_res.status_code == 200
    assert len(list_res.json()["policies"]) == 1

    # Gateway chat without explicit model should route using 'code-flagship'
    chat_res = client.post(
        "/api/v1/gateway/chat",
        json={
            "prompt": "Implement a Python algorithm to parse JSON and debug API errors.",
            "use_cache": False,
        },
    )
    assert chat_res.status_code == 200
    body = chat_res.json()
    assert body["model"] == "gemini-2.5-pro"
    assert body["routing"]["task_category"] == "code_generation"
    assert body["routing"]["policy_name"] == "code-flagship"
    assert body["routing"]["strategy"] == "quality_first"
    assert "gemini-2.5-pro" in body["routing"]["routing_reason"]

    # Verify routing metadata persisted on GatewayRequest
    persisted = get_gateway_request_by_request_id(db_session, body["request_id"])
    assert persisted is not None
    assert persisted.task_category == "code_generation"
    assert persisted.routing_strategy == "quality_first"
    assert persisted.complexity_score is not None
