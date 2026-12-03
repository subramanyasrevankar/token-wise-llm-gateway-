"""Unit and integration tests for the Phase 1 Core Gateway."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.cache.exact import ExactCache
from app.cache.manager import CacheManager
from app.cache.semantic import SemanticCache
from app.config.settings import Settings
from app.gateway.schemas import GatewayChatRequest, GatewayMessage
from app.gateway.service import GatewayService
from app.providers.exceptions import (
    ProviderAuthError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from app.providers.registry import ProviderRegistry
from app.repositories.gateway_request_repository import get_gateway_request_by_request_id
from tests.conftest import FakeProvider


def test_gateway_service_optimizes_caches_tracks_usage_and_persists(
    db_session: Session,
    test_settings: Settings,
) -> None:
    provider = FakeProvider(
        response_text="Containers package apps with dependencies.",
        input_tokens=6,
        output_tokens=12,
    )
    registry = ProviderRegistry(
        default_provider="gemini",
        default_model="gemini-flash-lite-latest",
    )
    registry.register(provider)
    cache_manager = CacheManager(
        exact_cache=ExactCache(in_memory_fallback=True),
        semantic_cache=SemanticCache(in_memory_fallback=True),
    )

    service = GatewayService(
        settings=test_settings,
        db=db_session,
        registry=registry,
        cache_manager=cache_manager,
    )

    verbose_prompt = "Could you please explain Docker in simple and easy-to-understand terms?"
    first = service.process_chat(GatewayChatRequest(prompt=verbose_prompt))

    # Validate UUID request_id
    UUID(first.request_id)
    assert first.success is True
    assert first.provider == "gemini"
    assert first.model == "gemini-flash-lite-latest"
    assert first.optimization.applied is True
    assert len(first.optimization.optimized_prompt) < len(verbose_prompt)
    assert first.usage.tokens_saved >= 1
    assert first.cache.hit is False
    assert first.usage.input_tokens == 6
    assert first.usage.output_tokens == 12
    assert first.usage.total_tokens == 18
    assert first.cost.estimated_cost > Decimal("0")
    assert len(provider.calls) == 1

    # Verify DB persistence
    persisted = get_gateway_request_by_request_id(db_session, first.request_id)
    assert persisted is not None
    assert persisted.status == "success"
    assert persisted.served_from_cache is False

    # Second identical request should hit exact cache and skip provider
    second = service.process_chat(GatewayChatRequest(prompt=verbose_prompt))
    assert second.request_id != first.request_id
    assert second.cache.hit is True
    assert second.cache.cache_type == "exact"
    assert second.response == first.response
    assert second.cost.estimated_cost == Decimal("0.000000")
    assert len(provider.calls) == 1


def test_gateway_service_respects_optimize_false_and_cache_false(
    db_session: Session,
    test_settings: Settings,
) -> None:
    provider = FakeProvider()
    registry = ProviderRegistry()
    registry.register(provider)
    cache_manager = CacheManager(
        exact_cache=ExactCache(in_memory_fallback=True),
        semantic_cache=SemanticCache(in_memory_fallback=True),
    )

    service = GatewayService(
        settings=test_settings,
        db=db_session,
        registry=registry,
        cache_manager=cache_manager,
    )

    prompt = "Could you please explain Docker?"
    res = service.process_chat(
        GatewayChatRequest(prompt=prompt, optimize_prompt=False, use_cache=False)
    )
    assert res.optimization.applied is False
    assert res.optimization.optimized_prompt == prompt
    assert res.cache.hit is False
    assert cache_manager.get_stats().exact_entries == 0


def test_gateway_chat_endpoint_returns_standardized_response(client: TestClient) -> None:
    response = client.post(
        "/api/v1/gateway/chat",
        json={
            "messages": [
                {"role": "system", "content": "Be concise."},
                {"role": "user", "content": "What is Kubernetes?"},
            ],
            "model": "gemini-2.5-pro",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    UUID(body["request_id"])
    assert body["provider"] == "gemini"
    assert body["model"] == "gemini-2.5-pro"
    assert body["response"] == "Mocked LLM response"
    assert body["usage"]["total_tokens"] == 30
    assert body["cost"]["currency"] == "USD"
    assert body["latency_ms"] >= 0.0


def test_gateway_models_endpoint_lists_registered_models(client: TestClient) -> None:
    response = client.get("/api/v1/gateway/models")
    assert response.status_code == 200
    body = response.json()
    assert body["default_provider"] == "gemini"
    assert len(body["models"]) == 2
    assert {m["model_id"] for m in body["models"]} == {
        "gemini-flash-lite-latest",
        "gemini-2.5-pro",
    }


@pytest.mark.parametrize(
    ("exc", "expected_status"),
    [
        (ProviderAuthError("bad key"), 401),
        (ProviderRateLimitError("rate limited"), 429),
        (ProviderTimeoutError("timed out"), 504),
    ],
)
def test_gateway_chat_maps_provider_errors_to_http_status(
    db_session: Session,
    exc: Exception,
    expected_status: int,
) -> None:
    from app.db.database import get_db
    from app.main import app
    from app.routes.gateway import get_provider_registry

    failing_provider = FakeProvider(error_to_raise=exc)
    registry = ProviderRegistry()
    registry.register(failing_provider)

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_provider_registry] = lambda: registry

    with TestClient(app) as test_client:
        res = test_client.post(
            "/api/v1/gateway/chat",
            json={"prompt": "Hello", "use_cache": False, "fallback_models": []},
        )
        assert res.status_code == expected_status

    app.dependency_overrides.clear()
