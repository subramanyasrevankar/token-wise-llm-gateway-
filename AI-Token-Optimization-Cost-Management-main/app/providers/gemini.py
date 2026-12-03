"""Google Gemini provider adapter implementing BaseLLMProvider."""

from __future__ import annotations

from collections.abc import Iterator
import time

from google import genai
from google.genai import types as genai_types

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


DEFAULT_GEMINI_MODELS: tuple[ModelInfo, ...] = (
    ModelInfo(
        provider="gemini",
        model_id="gemini-flash-lite-latest",
        display_name="Gemini Flash Lite (Latest)",
        input_cost_per_million=0.075,
        output_cost_per_million=0.30,
        context_window=1_000_000,
        supports_streaming=True,
        quality_tier="economy",
    ),
    ModelInfo(
        provider="gemini",
        model_id="gemini-3.8-flash",
        display_name="Gemini 3.8 Flash",
        input_cost_per_million=0.10,
        output_cost_per_million=0.40,
        context_window=1_000_000,
        supports_streaming=True,
        quality_tier="standard",
    ),
    ModelInfo(
        provider="gemini",
        model_id="gemini-2.5-flash",
        display_name="Gemini 2.5 Flash",
        input_cost_per_million=0.15,
        output_cost_per_million=0.60,
        context_window=1_000_000,
        supports_streaming=True,
        quality_tier="standard",
    ),
    ModelInfo(
        provider="gemini",
        model_id="gemini-2.5-pro",
        display_name="Gemini 2.5 Pro",
        input_cost_per_million=1.25,
        output_cost_per_million=5.00,
        context_window=2_000_000,
        supports_streaming=True,
        quality_tier="flagship",
    ),
)


class GeminiProvider(BaseLLMProvider):
    """Google Gemini adapter using the google-genai SDK."""

    provider_name = "gemini"

    def __init__(self, settings: Settings, client: genai.Client | None = None) -> None:
        self._settings = settings
        self._client = client

    def is_configured(self) -> bool:
        """Return True if a Gemini API key or injected client is available."""

        return self._client is not None or bool(self._settings.gemini_api_key.strip())

    def _get_client(self) -> genai.Client:
        if self._client is not None:
            return self._client

        api_key = self._settings.gemini_api_key.strip()
        if not api_key:
            raise ProviderConfigError("Gemini API key is not configured.")

        self._client = genai.Client(api_key=api_key)
        return self._client

    def list_models(self) -> list[ModelInfo]:
        """Return configured Gemini models, honoring settings overrides for the default model."""

        models: list[ModelInfo] = []
        default_model_id = self._settings.gemini_model
        seen_ids: set[str] = set()

        for model in DEFAULT_GEMINI_MODELS:
            seen_ids.add(model.model_id)
            if (
                model.model_id == default_model_id
                and (
                    self._settings.input_cost_per_million_tokens > 0
                    or self._settings.output_cost_per_million_tokens > 0
                )
            ):
                models.append(
                    ModelInfo(
                        provider=model.provider,
                        model_id=model.model_id,
                        display_name=model.display_name,
                        input_cost_per_million=self._settings.input_cost_per_million_tokens,
                        output_cost_per_million=self._settings.output_cost_per_million_tokens,
                        context_window=model.context_window,
                        supports_streaming=model.supports_streaming,
                        quality_tier=model.quality_tier,
                    )
                )
            else:
                models.append(model)

        if default_model_id and default_model_id not in seen_ids:
            models.insert(
                0,
                ModelInfo(
                    provider="gemini",
                    model_id=default_model_id,
                    display_name=default_model_id,
                    input_cost_per_million=self._settings.input_cost_per_million_tokens,
                    output_cost_per_million=self._settings.output_cost_per_million_tokens,
                ),
            )

        return models

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Send a standardized LLMRequest to Gemini and return LLMResponse."""

        client = self._get_client()
        contents, config = self._build_gemini_payload(request)
        start = time.perf_counter()

        try:
            response = client.models.generate_content(
                model=request.model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            raise self._map_exception(exc) from exc

        latency_ms = (time.perf_counter() - start) * 1000.0
        text = getattr(response, "text", None)
        if not text:
            raise ProviderError("Gemini returned an empty response.")

        usage = self._extract_usage(
            response=response,
            messages=request.messages,
            output_text=text,
            model=request.model,
        )

        return LLMResponse(
            text=text.strip(),
            provider=self.provider_name,
            model=request.model,
            usage=usage,
            latency_ms=round(latency_ms, 2),
        )

    def stream(self, request: LLMRequest) -> Iterator[str]:
        """Stream text chunks from Gemini."""

        client = self._get_client()
        contents, config = self._build_gemini_payload(request)

        try:
            stream_iter = client.models.generate_content_stream(
                model=request.model,
                contents=contents,
                config=config,
            )
            for chunk in stream_iter:
                chunk_text = getattr(chunk, "text", None)
                if chunk_text:
                    yield chunk_text
        except Exception as exc:
            raise self._map_exception(exc) from exc

    def count_tokens(self, text: str, model: str | None = None) -> int:
        """Count tokens with Gemini's tokenizer, falling back to local heuristic on failure."""

        normalized_text = text.strip()
        if not normalized_text:
            return 0

        if not self.is_configured():
            return estimate_token_count(normalized_text)

        target_model = model or self._settings.gemini_model
        try:
            client = self._get_client()
            response = client.models.count_tokens(
                model=target_model,
                contents=normalized_text,
            )
            total_tokens = getattr(response, "total_tokens", None)
            if total_tokens is not None:
                return int(total_tokens)
        except Exception:
            pass

        return estimate_token_count(normalized_text)

    def health_check(self) -> ProviderHealth:
        """Verify Gemini configuration and basic connectivity."""

        if not self.is_configured():
            return ProviderHealth(
                provider=self.provider_name,
                configured=False,
                healthy=False,
                detail="GEMINI_API_KEY is not configured.",
            )

        start = time.perf_counter()
        try:
            client = self._get_client()
            client.models.count_tokens(
                model=self._settings.gemini_model,
                contents="health check",
            )
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return ProviderHealth(
                provider=self.provider_name,
                configured=True,
                healthy=True,
                detail="ok",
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

    def _build_gemini_payload(
        self, request: LLMRequest
    ) -> tuple[str, genai_types.GenerateContentConfig | None]:
        system_parts: list[str] = []
        conversation_parts: list[str] = []

        for msg in request.messages:
            if msg.role == "system":
                system_parts.append(msg.content.strip())
            elif len(request.messages) == 1:
                conversation_parts.append(msg.content)
            else:
                prefix = "User" if msg.role == "user" else "Assistant"
                conversation_parts.append(f"{prefix}: {msg.content}")

        contents = "\n\n".join(conversation_parts).strip()

        config_kwargs: dict[str, object] = {}
        if system_parts:
            config_kwargs["system_instruction"] = "\n\n".join(system_parts)
        if request.temperature is not None:
            config_kwargs["temperature"] = request.temperature
        if request.max_tokens is not None:
            config_kwargs["max_output_tokens"] = request.max_tokens

        config = genai_types.GenerateContentConfig(**config_kwargs) if config_kwargs else None
        return contents, config

    def _extract_usage(
        self,
        *,
        response: object,
        messages: list[ChatMessage],
        output_text: str,
        model: str,
    ) -> TokenUsage:
        usage_meta = getattr(response, "usage_metadata", None)
        if usage_meta is not None:
            prompt_tokens = getattr(usage_meta, "prompt_token_count", None)
            candidate_tokens = getattr(usage_meta, "candidates_token_count", None)
            total_tokens = getattr(usage_meta, "total_token_count", None)
            if prompt_tokens is not None and candidate_tokens is not None:
                in_tok = int(prompt_tokens)
                out_tok = int(candidate_tokens)
                tot_tok = int(total_tokens) if total_tokens is not None else calculate_total_tokens(in_tok, out_tok)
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

    def _map_exception(self, exc: Exception) -> ProviderError:
        if isinstance(exc, ProviderError):
            return exc

        msg = str(exc).lower()
        if "quota" in msg or "resource_exhausted" in msg or "429" in msg:
            return ProviderRateLimitError("Gemini quota or rate limit exceeded.")
        if "api key" in msg or "unauthorized" in msg or "401" in msg or "403" in msg:
            return ProviderAuthError("Gemini API key was rejected.")
        if "503" in msg or "unavailable" in msg or "overloaded" in msg or "high demand" in msg:
            return ProviderUnavailableError(f"Gemini model temporarily unavailable: {exc}")
        if "timeout" in msg or "timed out" in msg or "deadline" in msg:
            return ProviderTimeoutError("Gemini request timed out.")
        if "network" in msg or "connection" in msg or "unreachable" in msg:
            return ProviderNetworkError("Network error communicating with Gemini.")
        return ProviderError(f"Gemini API error: {exc}")
