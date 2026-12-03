"""Unit and integration tests for Phase 6 (Reliability) and Phase 7 (Observability)."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi.testclient import TestClient

from app.observability.redaction import redact_sensitive_text
from app.providers.base import BaseLLMProvider
from app.providers.exceptions import ProviderAuthError, ProviderRateLimitError, ProviderTimeoutError
from app.providers.registry import ProviderRegistry
from app.providers.types import (
    ChatMessage,
    LLMRequest,
    LLMResponse,
    ModelInfo,
    ProviderHealth,
    TokenUsage,
)
from app.reliability.circuit_breaker import CircuitBreaker, CircuitBreakerRegistry, CircuitState
from app.reliability.executor import ReliableExecutor
from app.reliability.retry import RetryPolicy
from tests.conftest import FakeProvider


def test_circuit_breaker_state_transitions() -> None:
    now = [0.0]
    cb = CircuitBreaker(
        "gemini",
        failure_threshold=2,
        recovery_timeout_seconds=10.0,
        clock=lambda: now[0],
    )
    assert cb.state == CircuitState.CLOSED
    assert cb.allow_request() is True

    cb.record_failure()
    assert cb.state == CircuitState.CLOSED
    cb.record_failure()
    assert cb.state == CircuitState.OPEN
    assert cb.allow_request() is False

    # Advance past recovery timeout -> HALF_OPEN
    now[0] = 11.0
    assert cb.state == CircuitState.HALF_OPEN
    assert cb.allow_request() is True
    assert cb.allow_request() is False  # half_open_max_calls = 1

    cb.record_success()
    assert cb.state == CircuitState.CLOSED


def test_reliable_executor_retries_and_falls_back_with_degradation_tracking() -> None:
    class FlakyGemini(FakeProvider):
        def __init__(self) -> None:
            super().__init__(configured=True)
            self.fail_count = 0

        def generate(self, request: LLMRequest) -> LLMResponse:
            self.fail_count += 1
            raise ProviderTimeoutError("Upstream timeout")

    class BackupOpenAI(BaseLLMProvider):
        provider_name = "openai"

        def is_configured(self) -> bool:
            return True

        def list_models(self) -> list[ModelInfo]:
            return [
                ModelInfo(
                    provider="openai",
                    model_id="gpt-4o-mini",
                    display_name="GPT-4o Mini",
                    input_cost_per_million=0.15,
                    output_cost_per_million=0.60,
                    quality_tier="economy",
                )
            ]

        def generate(self, request: LLMRequest) -> LLMResponse:
            return LLMResponse(
                text="Fallback answer",
                provider="openai",
                model=request.model,
                usage=TokenUsage(input_tokens=5, output_tokens=5, total_tokens=10),
                latency_ms=8.0,
            )

        def stream(self, request: LLMRequest) -> Iterator[str]:
            yield "Fallback answer"

        def count_tokens(self, text: str, model: str | None = None) -> int:
            return len(text.split())

        def health_check(self) -> ProviderHealth:
            return ProviderHealth(provider="openai", configured=True, healthy=True, detail="ok")

    flaky = FlakyGemini()
    backup = BackupOpenAI()
    registry = ProviderRegistry(default_provider="gemini", default_model="gemini-2.5-pro")
    registry.register(flaky)
    registry.register(backup)

    executor = ReliableExecutor(
        registry=registry,
        circuit_breakers=CircuitBreakerRegistry(failure_threshold=5),
        retry_policy=RetryPolicy(max_retries=2, base_delay_seconds=0.01),
        sleep_fn=lambda _: None,
    )

    result = executor.execute(
        request=LLMRequest(
            messages=[ChatMessage(role="user", content="Explain Raft")],
            model="gemini-2.5-pro",
        ),
        primary_provider="gemini",
        fallback_models=["openai:gpt-4o-mini"],
    )

    assert result.response.text == "Fallback answer"
    assert result.retry_count == 2  # 2 retries on primary before fallback
    assert flaky.fail_count == 3
    assert result.fallback_used is True
    assert result.quality_degraded is True  # flagship -> economy
    assert result.final_provider == "openai"
    assert result.final_model == "gpt-4o-mini"


def test_retry_policy_does_not_retry_non_retryable_auth_error() -> None:
    policy = RetryPolicy(max_retries=3)
    assert policy.is_retryable(ProviderAuthError("invalid key")) is False
    assert policy.is_retryable(ProviderRateLimitError("429", retry_after_seconds=4.0)) is True
    assert policy.compute_delay(0, ProviderRateLimitError("429", retry_after_seconds=4.0)) == 4.0


def test_redaction_masks_secrets_and_emails() -> None:
    text = "Use sk-1234567890abcdef1234 or Bearer abcdef1234567890abcd and email me@example.com"
    masked = redact_sensitive_text(text)
    assert "sk-1234567890abcdef1234" not in masked
    assert "abcdef1234567890abcd" not in masked
    assert "me@example.com" not in masked
    assert "[REDACTED_API_KEY]" in masked
    assert "[REDACTED_EMAIL]" in masked

    full = redact_sensitive_text(text, redact_full=True)
    assert full.startswith("[REDACTED len=")


def test_observability_analytics_explorer_and_prometheus_metrics(client: TestClient) -> None:
    r1 = client.post(
        "/api/v1/gateway/chat",
        json={"prompt": "What is Docker?", "tenant_id": "obs-t1", "project_id": "obs-p1"},
    )
    assert r1.status_code == 200
    req_id = r1.json()["request_id"]
    assert r1.json()["reliability"]["final_provider"] == "gemini"

    # Overview analytics
    ov = client.get("/api/v1/analytics/overview")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["total_requests"] == 1
    assert ov_data["p95_latency_ms"] >= 0.0
    assert len(ov_data["time_series"]) == 1

    # Request Explorer list + filter + detail
    exp = client.get("/api/v1/analytics/requests", params={"tenant_id": "obs-t1"})
    assert exp.status_code == 200
    assert exp.json()["total_items"] == 1
    assert exp.json()["items"][0]["request_id"] == req_id

    detail = client.get(f"/api/v1/analytics/requests/{req_id}")
    assert detail.status_code == 200
    assert detail.json()["project_id"] == "obs-p1"

    # Model and Provider analytics
    models_res = client.get("/api/v1/analytics/models")
    assert models_res.status_code == 200
    assert len(models_res.json()["models"]) == 1

    provs_res = client.get("/api/v1/analytics/providers")
    assert provs_res.status_code == 200
    assert provs_res.json()["providers"][0]["circuit_state"] == "CLOSED"

    # Prometheus /metrics
    metrics_res = client.get("/metrics")
    assert metrics_res.status_code == 200
    assert "gateway_requests_total" in metrics_res.text
    assert "gateway_request_latency_ms_bucket" in metrics_res.text
