"""Unit and integration tests for Phase 2 multi-provider support."""

from __future__ import annotations

from decimal import Decimal
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.main import app as fastapi_app
from app.providers.anthropic import AnthropicProvider
from app.providers.exceptions import (
    ProviderAuthError,
    ProviderConfigError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from app.providers.groq import GroqProvider
from app.providers.openai import OpenAIProvider
from app.providers.registry import ProviderRegistry, build_default_registry
from app.providers.types import ChatMessage, LLMRequest
from app.routes.gateway import get_provider_registry
from tests.conftest import FakeProvider


def test_openai_provider_unconfigured_handles_missing_key_gracefully() -> None:
    settings = Settings(openai_api_key="", database_url="", redis_url="")
    provider = OpenAIProvider(settings=settings)

    assert provider.is_configured() is False
    health = provider.health_check()
    assert health.provider == "openai"
    assert health.configured is False
    assert health.healthy is False

    with pytest.raises(ProviderConfigError):
        provider.generate(
            LLMRequest(
                messages=[ChatMessage(role="user", content="hello")],
                model="gpt-4o-mini",
            )
        )


def test_anthropic_provider_unconfigured_handles_missing_key_gracefully() -> None:
    settings = Settings(anthropic_api_key="", database_url="", redis_url="")
    provider = AnthropicProvider(settings=settings)

    assert provider.is_configured() is False
    health = provider.health_check()
    assert health.provider == "anthropic"
    assert health.configured is False
    assert health.healthy is False

    with pytest.raises(ProviderConfigError):
        provider.generate(
            LLMRequest(
                messages=[ChatMessage(role="user", content="hello")],
                model="claude-3-5-haiku-latest",
            )
        )


def test_openai_provider_generate_usage_and_cost() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(
            200,
            json={
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Hello from OpenAI!"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "total_tokens": 150,
                },
            },
        )

    client = httpx.Client(
        base_url="https://api.openai.com/v1",
        transport=httpx.MockTransport(handler),
    )
    provider = OpenAIProvider(settings=Settings(openai_api_key="sk-test"), client=client)

    res = provider.generate(
        LLMRequest(
            messages=[ChatMessage(role="user", content="Hi")],
            model="gpt-4o-mini",
        )
    )
    assert res.text == "Hello from OpenAI!"
    assert res.provider == "openai"
    assert res.model == "gpt-4o-mini"
    assert res.usage.input_tokens == 100
    assert res.usage.output_tokens == 50
    assert res.usage.total_tokens == 150
    assert res.usage.estimated is False
    assert res.finish_reason == "stop"

    cost = provider.calculate_cost(
        model_id="gpt-4o-mini",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    )
    assert cost == Decimal("0.750000")


def test_anthropic_provider_generate_system_prompt_usage_and_cost() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/messages"
        body = json.loads(request.content.decode("utf-8"))
        assert body["system"] == "Be concise."
        assert body["messages"] == [{"role": "user", "content": "Hi"}]
        return httpx.Response(
            200,
            json={
                "model": "claude-3-5-haiku-latest",
                "content": [{"type": "text", "text": "Hello from Claude!"}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 40, "output_tokens": 10},
            },
        )

    client = httpx.Client(
        base_url="https://api.anthropic.com/v1",
        transport=httpx.MockTransport(handler),
    )
    provider = AnthropicProvider(settings=Settings(anthropic_api_key="ant-test"), client=client)

    res = provider.generate(
        LLMRequest(
            messages=[
                ChatMessage(role="system", content="Be concise."),
                ChatMessage(role="user", content="Hi"),
            ],
            model="claude-3-5-haiku-latest",
        )
    )
    assert res.text == "Hello from Claude!"
    assert res.provider == "anthropic"
    assert res.usage.input_tokens == 40
    assert res.usage.output_tokens == 10
    assert res.usage.total_tokens == 50
    assert res.finish_reason == "end_turn"

    cost = provider.calculate_cost(
        model_id="claude-3-5-haiku-latest",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    )
    assert cost == Decimal("4.800000")


@pytest.mark.parametrize(
    ("status_code", "headers", "expected_exc"),
    [
        (401, {}, ProviderAuthError),
        (429, {"Retry-After": "12"}, ProviderRateLimitError),
        (503, {}, ProviderUnavailableError),
    ],
)
def test_openai_and_anthropic_map_http_errors(
    status_code: int,
    headers: dict[str, str],
    expected_exc: type[Exception],
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, headers=headers, json={"error": "failed"})

    client = httpx.Client(
        base_url="https://mock.local/v1",
        transport=httpx.MockTransport(handler),
    )
    openai_provider = OpenAIProvider(settings=Settings(openai_api_key="sk"), client=client)
    anthropic_provider = AnthropicProvider(settings=Settings(anthropic_api_key="ak"), client=client)

    req_openai = LLMRequest(messages=[ChatMessage(role="user", content="hi")], model="gpt-4o-mini")
    req_anthropic = LLMRequest(
        messages=[ChatMessage(role="user", content="hi")], model="claude-3-5-haiku-latest"
    )

    with pytest.raises(expected_exc) as exc_o:
        openai_provider.generate(req_openai)
    if expected_exc is ProviderRateLimitError:
        assert exc_o.value.retry_after_seconds == 12.0  # type: ignore[attr-defined]

    with pytest.raises(expected_exc) as exc_a:
        anthropic_provider.generate(req_anthropic)
    if expected_exc is ProviderRateLimitError:
        assert exc_a.value.retry_after_seconds == 12.0  # type: ignore[attr-defined]


def test_default_registry_registers_all_providers_and_resolves_models() -> None:
    settings = Settings(
        gemini_api_key="",
        openai_api_key="",
        anthropic_api_key="",
        groq_api_key="",
        database_url="",
        redis_url="",
    )
    registry = build_default_registry(settings)

    provider_names = [p.provider_name for p in registry.list_providers()]
    assert provider_names == ["gemini", "openai", "anthropic", "groq"]

    p_openai, m_openai = registry.resolve(model_id="gpt-4o-mini")
    assert p_openai.provider_name == "openai"
    assert m_openai == "gpt-4o-mini"

    p_anthropic, m_anthropic = registry.resolve(model_id="claude-3-5-sonnet-latest")
    assert p_anthropic.provider_name == "anthropic"
    assert m_anthropic == "claude-3-5-sonnet-latest"

    p_groq, m_groq = registry.resolve(model_id="openai/gpt-oss-20b")
    assert p_groq.provider_name == "groq"
    assert m_groq == "openai/gpt-oss-20b"


def test_groq_provider_generate_usage_and_cost() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/openai/v1/chat/completions"
        return httpx.Response(
            200,
            json={
                "model": "openai/gpt-oss-20b",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Hello from Groq!"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 50,
                    "completion_tokens": 25,
                    "total_tokens": 75,
                },
            },
        )

    client = httpx.Client(
        base_url="https://api.groq.com/openai/v1",
        transport=httpx.MockTransport(handler),
    )
    provider = GroqProvider(settings=Settings(groq_api_key="gsk-test"), client=client)
    res = provider.generate(
        LLMRequest(
            messages=[ChatMessage(role="user", content="Hi")],
            model="openai/gpt-oss-20b",
        )
    )
    assert res.text == "Hello from Groq!"
    assert res.provider == "groq"
    assert res.usage.total_tokens == 75
    cost = provider.calculate_cost(
        model_id="openai/gpt-oss-20b",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    )
    assert cost == Decimal("0.130000")


def test_providers_health_endpoint_returns_aggregated_status() -> None:
    registry = ProviderRegistry(default_provider="gemini", default_model="gemini-flash-lite-latest")
    registry.register(FakeProvider(configured=True))
    registry.register(OpenAIProvider(settings=Settings(openai_api_key="")))
    registry.register(AnthropicProvider(settings=Settings(anthropic_api_key="")))

    fastapi_app.dependency_overrides[get_provider_registry] = lambda: registry
    with TestClient(fastapi_app) as test_client:
        res = test_client.get("/api/v1/providers/health")
    fastapi_app.dependency_overrides.clear()

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["default_provider"] == "gemini"
    assert len(body["providers"]) == 3
    by_name = {item["provider"]: item for item in body["providers"]}
    assert by_name["gemini"]["configured"] is True
    assert by_name["gemini"]["healthy"] is True
    assert by_name["openai"]["configured"] is False
    assert by_name["anthropic"]["configured"] is False
