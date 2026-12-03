"""Fault-tolerant LLM executor with retries, circuit breakers, and fallback chains."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Callable

from app.providers.exceptions import ProviderConfigError, ProviderError, ProviderUnavailableError
from app.providers.registry import ProviderRegistry
from app.providers.types import LLMRequest, LLMResponse
from app.reliability.circuit_breaker import CircuitBreakerRegistry, CircuitState
from app.reliability.retry import RetryPolicy, sleep_with_policy

_TIER_RANK: dict[str, int] = {
    "economy": 1,
    "standard": 2,
    "flagship": 3,
}


@dataclass(slots=True, frozen=True)
class ExecutionAttempt:
    """Single provider/model execution attempt record."""

    provider: str
    model: str
    attempt: int
    success: bool
    latency_ms: float
    error: str | None = None
    circuit_state: str = CircuitState.CLOSED.value


@dataclass(slots=True)
class ExecutionResult:
    """Result of fault-tolerant LLM execution across retries and fallbacks."""

    response: LLMResponse
    retry_count: int = 0
    fallback_used: bool = False
    fallback_reason: str | None = None
    quality_degraded: bool = False
    final_provider: str = ""
    final_model: str = ""
    attempts: list[ExecutionAttempt] = field(default_factory=list)


class ReliableExecutor:
    """Executes LLM requests with retry, circuit breaking, and configurable fallback."""

    def __init__(
        self,
        registry: ProviderRegistry,
        *,
        circuit_breakers: CircuitBreakerRegistry | None = None,
        retry_policy: RetryPolicy | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._registry = registry
        self._breakers = circuit_breakers or CircuitBreakerRegistry()
        self._retry_policy = retry_policy or RetryPolicy()
        self._sleep_fn = sleep_fn

    def execute(
        self,
        *,
        request: LLMRequest,
        primary_provider: str,
        fallback_models: list[str] | tuple[str, ...] = (),
    ) -> ExecutionResult:
        """Execute request against primary (provider, model), falling back on failure."""

        candidates = self._build_candidate_chain(
            primary_provider=primary_provider,
            primary_model=request.model,
            fallback_models=fallback_models,
        )

        primary_tier = self._get_tier(primary_provider, request.model)
        attempts: list[ExecutionAttempt] = []
        total_retries = 0
        last_exc: Exception | None = None
        fallback_reasons: list[str] = []

        for idx, (prov_name, model_id) in enumerate(candidates):
            is_fallback = idx > 0
            try:
                provider = self._registry.get_provider(prov_name)
            except ProviderUnavailableError as exc:
                last_exc = exc
                fallback_reasons.append(f"{prov_name} unavailable")
                continue

            if not provider.is_configured():
                exc = ProviderConfigError(f"Provider '{prov_name}' is not configured.")
                if idx == 0 and len(candidates) == 1:
                    raise exc
                last_exc = exc
                fallback_reasons.append(f"{prov_name} not configured")
                continue

            breaker = self._breakers.get(prov_name)
            if not breaker.allow_request():
                exc = ProviderUnavailableError(f"Circuit breaker OPEN for provider '{prov_name}'.")
                last_exc = exc
                fallback_reasons.append(f"{prov_name} circuit OPEN")
                attempts.append(
                    ExecutionAttempt(
                        provider=prov_name,
                        model=model_id,
                        attempt=0,
                        success=False,
                        latency_ms=0.0,
                        error=str(exc),
                        circuit_state=CircuitState.OPEN.value,
                    )
                )
                continue

            candidate_request = LLMRequest(
                messages=request.messages,
                model=model_id,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
                timeout_seconds=request.timeout_seconds,
                metadata=request.metadata,
            )

            for attempt_num in range(self._retry_policy.max_retries + 1):
                if attempt_num > 0:
                    total_retries += 1
                    sleep_with_policy(
                        self._retry_policy,
                        attempt=attempt_num - 1,
                        exc=last_exc,
                        sleep_fn=self._sleep_fn,
                    )

                t0 = time.perf_counter()
                try:
                    llm_response = provider.generate(candidate_request)
                    breaker.record_success()
                    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    attempts.append(
                        ExecutionAttempt(
                            provider=prov_name,
                            model=model_id,
                            attempt=attempt_num + 1,
                            success=True,
                            latency_ms=elapsed_ms,
                            circuit_state=breaker.state.value,
                        )
                    )
                    final_tier = self._get_tier(prov_name, model_id)
                    quality_degraded = is_fallback and (
                        _TIER_RANK.get(final_tier, 2) < _TIER_RANK.get(primary_tier, 2)
                    )
                    return ExecutionResult(
                        response=llm_response,
                        retry_count=total_retries,
                        fallback_used=is_fallback,
                        fallback_reason="; ".join(fallback_reasons) if is_fallback else None,
                        quality_degraded=quality_degraded,
                        final_provider=prov_name,
                        final_model=model_id,
                        attempts=attempts,
                    )
                except Exception as exc:
                    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    last_exc = exc
                    attempts.append(
                        ExecutionAttempt(
                            provider=prov_name,
                            model=model_id,
                            attempt=attempt_num + 1,
                            success=False,
                            latency_ms=elapsed_ms,
                            error=str(exc),
                            circuit_state=breaker.state.value,
                        )
                    )
                    if not self._retry_policy.is_retryable(exc):
                        # Non-retryable (e.g., auth error) -> do not trip circuit for user auth error,
                        # unless it's a provider-level failure; move to fallback if available.
                        fallback_reasons.append(f"{prov_name}:{model_id} failed ({exc})")
                        break

                    breaker.record_failure()
                    if attempt_num >= self._retry_policy.max_retries:
                        fallback_reasons.append(
                            f"{prov_name}:{model_id} exhausted retries ({exc})"
                        )

        if last_exc is not None:
            raise last_exc
        raise ProviderUnavailableError("No eligible LLM provider/model succeeded.")

    def _build_candidate_chain(
        self,
        *,
        primary_provider: str,
        primary_model: str,
        fallback_models: list[str] | tuple[str, ...],
    ) -> list[tuple[str, str]]:
        chain: list[tuple[str, str]] = [(primary_provider, primary_model)]
        seen: set[tuple[str, str]] = {(primary_provider, primary_model)}

        for item in fallback_models:
            if ":" in item:
                prov_name, model_id = item.split(":", 1)
            else:
                try:
                    prov, model_id = self._registry.resolve(model_id=item)
                    prov_name = prov.provider_name
                except ProviderError:
                    continue
            pair = (prov_name, model_id)
            if pair not in seen:
                seen.add(pair)
                chain.append(pair)

        return chain

    def _get_tier(self, provider_name: str, model_id: str) -> str:
        try:
            provider = self._registry.get_provider(provider_name)
            info = provider.get_model_info(model_id)
            if info is not None:
                return info.quality_tier
        except ProviderError:
            pass
        return "standard"
