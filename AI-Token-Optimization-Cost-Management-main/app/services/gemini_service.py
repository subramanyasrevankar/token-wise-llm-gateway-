from __future__ import annotations

from dataclasses import dataclass, field

from app.config.settings import Settings
from app.providers.exceptions import (
    ProviderAuthError,
    ProviderConfigError,
    ProviderError,
    ProviderNetworkError,
    ProviderRateLimitError,
)
from app.providers.registry import build_default_registry
from app.providers.types import ChatMessage, LLMRequest
from app.reliability.executor import ReliableExecutor
from app.reliability.retry import RetryPolicy
from app.utils.token_utils import estimate_token_count


class GeminiServiceError(Exception):
    """Base exception for Gemini service failures."""


class InvalidGeminiApiKeyError(GeminiServiceError):
    """Raised when the Gemini API key is missing or rejected."""


class GeminiNetworkError(GeminiServiceError):
    """Raised when the Gemini API cannot be reached reliably."""


class GeminiApiError(GeminiServiceError):
    """Raised when Gemini returns an application-level error."""


class GeminiQuotaError(GeminiServiceError):
    """Raised when Gemini quota or billing limits block the request."""


@dataclass(slots=True)
class GeminiService:
    """Service layer for /ask and /chat, backed by ProviderRegistry with Groq/multi-provider failover."""

    settings: Settings
    _provider_name: str = field(init=False, default="gemini")
    _model_id: str = field(init=False, default="")

    def __post_init__(self) -> None:
        registry = build_default_registry(self.settings)
        preferred = self.settings.default_provider
        provider = registry.get_provider(preferred)
        if not provider.is_configured():
            configured = [p for p in registry.list_providers() if p.is_configured()]
            if not configured:
                raise InvalidGeminiApiKeyError("No LLM provider API key is configured.")
            provider = configured[0]
            self._provider_name = provider.provider_name
            self._model_id = provider.list_models()[0].model_id
        else:
            self._provider_name = provider.provider_name
            _, self._model_id = registry.resolve(provider_name=self._provider_name)

    def generate_response(self, prompt: str) -> str:
        """Send a prompt through ReliableExecutor with automatic fallback to configured providers."""

        registry = build_default_registry(self.settings)
        fallback_models = [
            f"{p.provider_name}:{p.list_models()[0].model_id}"
            for p in registry.list_providers()
            if p.is_configured() and p.provider_name != self._provider_name and p.list_models()
        ]
        executor = ReliableExecutor(
            registry=registry,
            retry_policy=RetryPolicy(max_retries=self.settings.retry_max_retries),
        )
        try:
            result = executor.execute(
                request=LLMRequest(
                    messages=[ChatMessage(role="user", content=prompt)],
                    model=self._model_id,
                    timeout_seconds=self.settings.provider_timeout_seconds,
                ),
                primary_provider=self._provider_name,
                fallback_models=fallback_models,
            )
            return result.response.text
        except ProviderAuthError as exc:
            raise InvalidGeminiApiKeyError(str(exc)) from exc
        except ProviderRateLimitError as exc:
            raise GeminiQuotaError(str(exc)) from exc
        except ProviderNetworkError as exc:
            raise GeminiNetworkError(str(exc)) from exc
        except ProviderConfigError as exc:
            raise InvalidGeminiApiKeyError(str(exc)) from exc
        except ProviderError as exc:
            raise GeminiApiError(str(exc)) from exc

    def count_tokens(self, text: str) -> int:
        """Count tokens using the active provider or local heuristic fallback."""

        normalized_text = text.strip()
        if not normalized_text:
            return 0

        registry = build_default_registry(self.settings)
        provider = registry.get_provider(self._provider_name)
        return provider.count_tokens(normalized_text, model=self._model_id)
