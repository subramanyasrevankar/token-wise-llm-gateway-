"""OpenAI provider adapter implementing BaseLLMProvider via httpx."""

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


DEFAULT_OPENAI_MODELS: tuple[ModelInfo, ...] = (
    ModelInfo(
        provider="openai",
        model_id="gpt-4o-mini",
        display_name="GPT-4o Mini",
        input_cost_per_million=0.15,
        output_cost_per_million=0.60,
        context_window=128_000,
        supports_streaming=True,
        quality_tier="economy",
    ),
    ModelInfo(
        provider="openai",
        model_id="gpt-4.1-mini",
        display_name="GPT-4.1 Mini",
        input_cost_per_million=0.40,
        output_cost_per_million=1.60,
        context_window=1_000_000,
        supports_streaming=True,
        quality_tier="standard",
    ),
    ModelInfo(
        provider="openai",
        model_id="gpt-4o",
        display_name="GPT-4o",
        input_cost_per_million=2.50,
        output_cost_per_million=10.00,
        context_window=128_000,
        supports_streaming=True,
        quality_tier="flagship",
    ),
    ModelInfo(
        provider="openai",
        model_id="o3-mini",
        display_name="o3 Mini",
        input_cost_per_million=1.10,
        output_cost_per_million=4.40,
        context_window=200_000,
        supports_streaming=True,
        quality_tier="flagship",
    ),
)


class OpenAIProvider(BaseLLMProvider):
    """OpenAI Chat Completions adapter using httpx."""

    provider_name = "openai"

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._settings = settings
        self._client = client

    def is_configured(self) -> bool:
        """Return True if an OpenAI API key or injected client is available."""

        return self._client is not None or bool(self._settings.openai_api_key.strip())

    def _get_client(self, timeout: float | None = None) -> httpx.Client:
        if self._client is not None:
            return self._client

        api_key = self._settings.openai_api_key.strip()
        if not api_key:
            raise ProviderConfigError("OpenAI API key is not configured.")

        return httpx.Client(
            base_url=self._settings.openai_base_url.rstrip("/"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=timeout or self._settings.provider_timeout_seconds,
        )

    def list_models(self) -> list[ModelInfo]:
        """Return supported OpenAI models."""

        models = list(DEFAULT_OPENAI_MODELS)
        default_id = self._settings.openai_default_model.strip()
        if default_id and all(m.model_id != default_id for m in models):
            models.insert(
                0,
                ModelInfo(
                    provider="openai",
                    model_id=default_id,
                    display_name=default_id,
                    input_cost_per_million=0.15,
                    output_cost_per_million=0.60,
                ),
            )
        return models

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Execute a synchronous chat completion request against OpenAI."""

        client = self._get_client(timeout=request.timeout_seconds)
        payload = self._build_payload(request, stream=False)
        start = time.perf_counter()

        try:
            response = client.post("/chat/completions", json=payload)
            self._raise_for_status(response)
            data = response.json()
        except ProviderError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("OpenAI request timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderNetworkError(f"Network error calling OpenAI: {exc}") from exc
        except ValueError as exc:
            raise ProviderError("OpenAI returned invalid JSON.") from exc

        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError("OpenAI returned no completion choices.")

        message = choices[0].get("message") or {}
        text = (message.get("content") or "").strip()
        if not text:
            raise ProviderError("OpenAI returned an empty response.")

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
            finish_reason=choices[0].get("finish_reason"),
        )

    def stream(self, request: LLMRequest) -> Iterator[str]:
        """Stream chat completion chunks from OpenAI."""

        client = self._get_client(timeout=request.timeout_seconds)
        payload = self._build_payload(request, stream=True)

        try:
            with client.stream("POST", "/chat/completions", json=payload) as response:
                self._raise_for_status(response)
                for line in response.iter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    raw = line[len("data:"):].strip()
                    if raw == "[DONE]":
                        break
                    chunk = json.loads(raw)
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content")
                    if content:
                        yield content
        except ProviderError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("OpenAI stream timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderNetworkError(f"Network error streaming from OpenAI: {exc}") from exc

    def count_tokens(self, text: str, model: str | None = None) -> int:
        """Estimate token count for OpenAI models."""

        return estimate_token_count(text)

    def health_check(self) -> ProviderHealth:
        """Check OpenAI configuration and API reachability."""

        if not self.is_configured():
            return ProviderHealth(
                provider=self.provider_name,
                configured=False,
                healthy=False,
                detail="OPENAI_API_KEY is not configured.",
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
        payload: dict[str, object] = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": stream,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        return payload

    def _extract_usage(
        self,
        *,
        data: dict,
        messages: list[ChatMessage],
        output_text: str,
    ) -> TokenUsage:
        usage = data.get("usage")
        if isinstance(usage, dict) and "prompt_tokens" in usage and "completion_tokens" in usage:
            in_tok = int(usage["prompt_tokens"])
            out_tok = int(usage["completion_tokens"])
            tot_tok = int(usage.get("total_tokens", calculate_total_tokens(in_tok, out_tok)))
            return TokenUsage(
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=tot_tok,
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
            raise ProviderAuthError("OpenAI API key was rejected.")
        if status_code == 429:
            retry_after = self._parse_retry_after(response.headers.get("Retry-After"))
            raise ProviderRateLimitError(
                "OpenAI rate limit or quota exceeded.",
                retry_after_seconds=retry_after,
            )
        if status_code >= 500:
            raise ProviderUnavailableError(f"OpenAI service error (HTTP {status_code}).")
        raise ProviderError(f"OpenAI API returned HTTP {status_code}: {response.text}")

    @staticmethod
    def _parse_retry_after(value: str | None) -> float | None:
        if not value:
            return None
        try:
            return float(value)
        except ValueError:
            return None
