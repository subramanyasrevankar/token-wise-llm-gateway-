"""Unit tests for provider abstractions, GeminiProvider, and ProviderRegistry."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.config.settings import Settings
from app.providers.exceptions import (
    ProviderAuthError,
    ProviderConfigError,
    ProviderNetworkError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.providers.gemini import GeminiProvider
from app.providers.registry import ProviderRegistry, build_default_registry
from app.providers.types import ChatMessage, LLMRequest


def test_gemini_provider_unconfigured_does_not_crash_on_init() -> None:
    settings = Settings(gemini_api_key="", database_url="", redis_url="")
    provider = GeminiProvider(settings=settings)

    assert provider.is_configured() is False
    assert provider.count_tokens("hello world") == 2

    health = provider.health_check()
    assert health.configured is False
    assert health.healthy is False

    with pytest.raises(ProviderConfigError):
        provider.generate(
            LLMRequest(
                messages=[ChatMessage(role="user", content="hello")],
                model="gemini-flash-lite-latest",
            )
        )


def test_gemini_provider_extracts_usage_metadata_and_calculates_cost() -> None:
    class MockModels:
        def generate_content(self, *, model: str, contents: str, config=None):
            return SimpleNamespace(
                text="Docker is a containerization platform.",
                usage_metadata=SimpleNamespace(
                    prompt_token_count=100,
                    candidates_token_count=50,
                    total_token_count=150,
                ),
            )

    mock_client = SimpleNamespace(models=MockModels())
    settings = Settings(gemini_api_key="test-key", gemini_model="gemini-flash-lite-latest")
    provider = GeminiProvider(settings=settings, client=mock_client)

    response = provider.generate(
        LLMRequest(
            messages=[ChatMessage(role="user", content="Explain Docker")],
            model="gemini-flash-lite-latest",
        )
    )

    assert response.text == "Docker is a containerization platform."
    assert response.provider == "gemini"
    assert response.model == "gemini-flash-lite-latest"
    assert response.usage.input_tokens == 100
    assert response.usage.output_tokens == 50
    assert response.usage.total_tokens == 150
    assert response.usage.estimated is False

    cost = provider.calculate_cost(
        model_id="gemini-flash-lite-latest",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    )
    assert cost == Decimal("0.375000")


@pytest.mark.parametrize(
    ("error_msg", "expected_exc"),
    [
        ("429 RESOURCE_EXHAUSTED quota exceeded", ProviderRateLimitError),
        ("401 Unauthorized API key invalid", ProviderAuthError),
        ("Request timeout exceeded deadline", ProviderTimeoutError),
        ("Network connection reset by peer", ProviderNetworkError),
    ],
)
def test_gemini_provider_maps_upstream_errors(error_msg: str, expected_exc: type[Exception]) -> None:
    class FailingModels:
        def generate_content(self, *, model: str, contents: str, config=None):
            raise RuntimeError(error_msg)

    mock_client = SimpleNamespace(models=FailingModels())
    settings = Settings(gemini_api_key="test-key")
    provider = GeminiProvider(settings=settings, client=mock_client)

    with pytest.raises(expected_exc):
        provider.generate(
            LLMRequest(
                messages=[ChatMessage(role="user", content="hi")],
                model="gemini-flash-lite-latest",
            )
        )


def test_provider_registry_resolves_default_and_explicit_models() -> None:
    settings = Settings(gemini_api_key="", gemini_model="gemini-flash-lite-latest")
    registry = build_default_registry(settings)

    provider, model_id = registry.resolve()
    assert provider.provider_name == "gemini"
    assert model_id == "gemini-flash-lite-latest"

    provider2, model_id2 = registry.resolve(model_id="gemini-2.5-pro")
    assert provider2.provider_name == "gemini"
    assert model_id2 == "gemini-2.5-pro"

    with pytest.raises(ProviderUnavailableError):
        registry.get_provider("nonexistent")
