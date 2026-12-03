"""Groq LLM provider adapter (OpenAI-compatible REST API via httpx)."""

from __future__ import annotations

import httpx

from app.config.settings import Settings
from app.providers.exceptions import ProviderConfigError
from app.providers.openai import OpenAIProvider
from app.providers.types import ModelInfo, ProviderHealth

DEFAULT_GROQ_MODELS: tuple[ModelInfo, ...] = (
    ModelInfo(
        provider="groq",
        model_id="openai/gpt-oss-20b",
        display_name="GPT-OSS 20B (Groq)",
        input_cost_per_million=0.05,
        output_cost_per_million=0.08,
        context_window=128_000,
        supports_streaming=True,
        quality_tier="economy",
    ),
    ModelInfo(
        provider="groq",
        model_id="qwen/qwen3.8-27b",
        display_name="Qwen 3.8 27B (Groq)",
        input_cost_per_million=0.20,
        output_cost_per_million=0.40,
        context_window=128_000,
        supports_streaming=True,
        quality_tier="standard",
    ),
    ModelInfo(
        provider="groq",
        model_id="openai/gpt-oss-120b",
        display_name="GPT-OSS 120B (Groq)",
        input_cost_per_million=0.59,
        output_cost_per_million=0.79,
        context_window=128_000,
        supports_streaming=True,
        quality_tier="flagship",
    ),
)


class GroqProvider(OpenAIProvider):
    """Groq adapter reusing OpenAI-compatible Chat Completions over httpx."""

    provider_name = "groq"

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        super().__init__(settings=settings, client=client)

    def is_configured(self) -> bool:
        return self._client is not None or bool(self._settings.groq_api_key.strip())

    def _get_client(self, timeout: float | None = None) -> httpx.Client:
        if self._client is not None:
            return self._client

        api_key = self._settings.groq_api_key.strip()
        if not api_key:
            raise ProviderConfigError("Groq API key is not configured.")

        return httpx.Client(
            base_url=self._settings.groq_base_url.rstrip("/"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=timeout or self._settings.provider_timeout_seconds,
        )

    def list_models(self) -> list[ModelInfo]:
        models = list(DEFAULT_GROQ_MODELS)
        default_id = self._settings.groq_default_model.strip()
        if default_id and all(m.model_id != default_id for m in models):
            models.insert(
                0,
                ModelInfo(
                    provider="groq",
                    model_id=default_id,
                    display_name=default_id,
                    input_cost_per_million=0.05,
                    output_cost_per_million=0.08,
                ),
            )
        return models

    def health_check(self) -> ProviderHealth:
        if not self.is_configured():
            return ProviderHealth(
                provider=self.provider_name,
                configured=False,
                healthy=False,
                detail="GROQ_API_KEY is not configured.",
            )
        return super().health_check()
