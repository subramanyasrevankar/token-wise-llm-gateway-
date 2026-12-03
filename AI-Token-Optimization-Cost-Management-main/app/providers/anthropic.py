"""Anthropic Claude provider adapter implementing BaseLLMProvider via httpx."""

from __future__ import annotations

from collections.abc import Iterator
import json
import time

import httpx

from app.config.settings import Settings
from app.providers.base import BaseLLMProvider
from app.providers.exceptions import (
    ProviderAuthError,
    ProviderConfigError,
    ProviderError,
    ProviderNetworkError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.providers.types import (
    ChatMessage,
    LLMRequest,
    LLMResponse,
    ModelInfo,
    ProviderHealth,
    TokenUsage,
)
from app.utils.token_utils import calculate_total_tokens, estimate_token_count


DEFAULT_ANTHROPIC_MODELS: tuple[ModelInfo, ...] = (
    ModelInfo(
        provider="anthropic",
        model_id="claude-3-5-haiku-latest",
        display_name="Claude 3.5 Haiku",
        input_cost_per_million=0.80,
        output_cost_per_million=4.00,
        context_window=200_000,
        supports_streaming=True,
        quality_tier="economy",
    ),
    ModelInfo(
        provider="anthropic",
        model_id="claude-3-5-sonnet-latest",
        display_name="Claude 3.5 Sonnet",
        input_cost_per_million=3.00,
        output_cost_per_million=15.00,
        context_window=200_000,
        supports_streaming=True,
        quality_tier="standard",
    ),
    ModelInfo(
        provider="anthropic",
        model_id="claude-3-7-sonnet-latest",
        display_name="Claude 3.7 Sonnet",
        input_cost_per_million=3.00,
        output_cost_per_million=15.00,
        context_window=200_000,
        supports_streaming=True,
        quality_tier="flagship",
    ),
)


class AnthropicProvider(BaseLLMProvider):
    """Anthropic Messages API adapter using httpx."""

    provider_name = "anthropic"

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._settings = settings
        self._client = client

    def is_configured(self) -> bool:
        """Return True if an Anthropic API key or injected client is available."""

        return self._client is not None or bool(self._settings.anthropic_api_key.strip())

    def _get_client(self, timeout: float | None = None) -> httpx.Client:
        if self._client is not None:
            return self._client

        api_key = self._settings.anthropic_api_key.strip()
        if not api_key:
            raise ProviderConfigError("Anthropic API key is not configured.")

        return httpx.Client(
            base_url=self._settings.anthropic_base_url.rstrip("/"),
            headers={
                "x-api-key": api_key,
                "anthropic-version": self._settings.anthropic_api_version,
                "content-type": "application/json",
            },
            timeout=timeout or self._settings.provider_timeout_seconds,
        )

    def list_models(self) -> list[ModelInfo]:
        """Return supported Anthropic models."""

        models = list(DEFAULT_ANTHROPIC_MODELS)
        default_id = self._settings.anthropic_default_model.strip()
        if default_id and all(m.model_id != default_id for m in models):
            models.insert(
                0,
                ModelInfo(
                    provider="anthropic",
                    model_id=default_id,
                    display_name=default_id,
                    input_cost_per_million=0.80,
                    output_cost_per_million=4.00,
                ),
            )
        return models

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Execute a synchronous Messages API request against Anthropic."""

        client = self._get_client(timeout=request.timeout_seconds)
        payload = self._build_payload(request, stream=False)
        start = time.perf_counter()

        try:
            response = client.post("/messages", json=payload)
            self._raise_for_status(response)
            data = response.json()
        except ProviderError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Anthropic request timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderNetworkError(f"Network error calling Anthropic: {exc}") from exc
        except ValueError as exc:
            raise ProviderError("Anthropic returned invalid JSON.") from exc

        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        text = self._extract_text(data)
        if not text:
            raise ProviderError("Anthropic returned an empty response.")

        usage = self._extract_usage(
            data=data,
            messages=request.messages,
            output_text=text,
        )

        return LLMResponse(
            text=text,
            provider=self.provider_name,
            model=data.get("model") or request.model,
            usage=usage,
            latency_ms=latency_ms,
            finish_reason=data.get("stop_reason"),
        )

    def stream(self, request: LLMRequest) -> Iterator[str]:
        """Stream Messages API text deltas from Anthropic."""

        client = self._get_client(timeout=request.timeout_seconds)
        payload = self._build_payload(request, stream=True)

        try:
            with client.stream("POST", "/messages", json=payload) as response:
                self._raise_for_status(response)
                for line in response.iter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    raw = line[len("data:"):].strip()
                    event = json.loads(raw)
                    if event.get("type") == "content_block_delta":
                        delta = event.get("delta") or {}
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            yield delta["text"]
        except ProviderError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Anthropic stream timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderNetworkError(f"Network error streaming from Anthropic: {exc}") from exc

    def count_tokens(self, text: str, model: str | None = None) -> int:
        """Estimate token count for Anthropic models."""

        return estimate_token_count(text)

    def health_check(self) -> ProviderHealth:
        """Check Anthropic configuration and API reachability."""

        if not self.is_configured():
            return ProviderHealth(
                provider=self.provider_name,
                configured=False,
                healthy=False,
                detail="ANTHROPIC_API_KEY is not configured.",
            )

        start = time.perf_counter()
        try:
            client = self._get_client(timeout=5.0)
            response = client.get("/models")
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            if response.status_code < 400:
                return ProviderHealth(
                    provider=self.provider_name,
                    configured=True,
                    healthy=True,
                    detail="ok",
                    latency_ms=latency_ms,
                )
            return ProviderHealth(
                provider=self.provider_name,
                configured=True,
                healthy=False,
                detail=f"HTTP {response.status_code}",
                latency_ms=latency_ms,
            )
        except Exception as exc:
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return ProviderHealth(
                provider=self.provider_name,
                configured=True,
                healthy=False,
                detail=str(exc),
                latency_ms=latency_ms,
            )

    def _build_payload(self, request: LLMRequest, *, stream: bool) -> dict[str, object]:
        system_parts: list[str] = []
        messages: list[dict[str, str]] = []

        for msg in request.messages:
            if msg.role == "system":
                system_parts.append(msg.content.strip())
            else:
                messages.append({"role": msg.role, "content": msg.content})

        if not messages:
            messages.append({"role": "user", "content": "\n\n".join(system_parts)})
            system_parts = []

        payload: dict[str, object] = {
            "model": request.model,
            "messages": messages,
            "max_tokens": request.max_tokens or 1024,
            "stream": stream,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        return payload

    def _extract_text(self, data: dict) -> str:
        blocks = data.get("content") or []
        parts: list[str] = []
        for block in blocks:
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if text:
                    parts.append(text)
        return "".join(parts).strip()

    def _extract_usage(
        self,
        *,
        data: dict,
        messages: list[ChatMessage],
        output_text: str,
    ) -> TokenUsage:
        usage = data.get("usage")
        if isinstance(usage, dict) and "input_tokens" in usage and "output_tokens" in usage:
            in_tok = int(usage["input_tokens"])
            out_tok = int(usage["output_tokens"])
            return TokenUsage(
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=calculate_total_tokens(in_tok, out_tok),
                estimated=False,
            )

        combined_input = "\n".join(m.content for m in messages)
        in_tok = estimate_token_count(combined_input)
        out_tok = estimate_token_count(output_text)
        return TokenUsage(
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=calculate_total_tokens(in_tok, out_tok),
            estimated=True,
        )

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return

        status_code = response.status_code
        if status_code in (401, 403):
            raise ProviderAuthError("Anthropic API key was rejected.")
        if status_code == 429:
            retry_after = self._parse_retry_after(response.headers.get("Retry-After"))
            raise ProviderRateLimitError(
                "Anthropic rate limit or quota exceeded.",
                retry_after_seconds=retry_after,
            )
        if status_code in (500, 502, 503, 529):
            raise ProviderUnavailableError(f"Anthropic service error (HTTP {status_code}).")
        raise ProviderError(f"Anthropic API returned HTTP {status_code}: {response.text}")

    @staticmethod
    def _parse_retry_after(value: str | None) -> float | None:
        if not value:
            return None
        try:
            return float(value)
        except ValueError:
            return None
