"""Provider registry for resolving LLM providers and models."""

from __future__ import annotations

from app.config.settings import Settings
from app.providers.anthropic import AnthropicProvider
from app.providers.base import BaseLLMProvider
from app.providers.exceptions import ProviderUnavailableError
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider
from app.providers.openai import OpenAIProvider
from app.providers.types import ModelInfo, ProviderHealth


class ProviderRegistry:
    """Central registry of configured LLM providers and their supported models."""

    def __init__(self, default_provider: str = "gemini", default_model: str = "gemini-flash-lite-latest") -> None:
        self._providers: dict[str, BaseLLMProvider] = {}
        self.default_provider = default_provider
        self.default_model = default_model

    def register(self, provider: BaseLLMProvider) -> None:
        """Register a provider adapter instance."""

        self._providers[provider.provider_name] = provider

    def get_provider(self, provider_name: str | None = None) -> BaseLLMProvider:
        """Return a registered provider by name (or the default provider)."""

        target = provider_name or self.default_provider
        provider = self._providers.get(target)
        if provider is None:
            raise ProviderUnavailableError(f"Provider '{target}' is not registered.")
        return provider

    def list_providers(self) -> list[BaseLLMProvider]:
        """Return all registered provider instances."""

        return list(self._providers.values())

    def list_models(self, *, only_configured: bool = False) -> list[ModelInfo]:
        """Return all models across registered providers."""

        models: list[ModelInfo] = []
        for provider in self._providers.values():
            if only_configured and not provider.is_configured():
                continue
            models.extend(provider.list_models())
        return models

    def resolve(
        self,
        *,
        provider_name: str | None = None,
        model_id: str | None = None,
    ) -> tuple[BaseLLMProvider, str]:
        """Resolve a (provider, model_id) pair from optional request overrides."""

        target_model = model_id or self.default_model

        if provider_name:
            provider = self.get_provider(provider_name)
            return provider, target_model

        if model_id:
            for provider in self._providers.values():
                if provider.get_model_info(model_id) is not None:
                    return provider, model_id

        provider = self.get_provider(self.default_provider)
        return provider, target_model


    def check_all_health(self) -> list[ProviderHealth]:
        """Run health_check() across all registered providers."""

        return [provider.health_check() for provider in self._providers.values()]


def build_default_registry(settings: Settings) -> ProviderRegistry:
    """Build a ProviderRegistry populated with Gemini, OpenAI, Anthropic, and Groq."""

    default_models = {
        "gemini": settings.gemini_model,
        "openai": settings.openai_default_model,
        "anthropic": settings.anthropic_default_model,
        "groq": settings.groq_default_model,
    }
    default_provider = settings.default_provider if settings.default_provider in default_models else "gemini"
    default_model = default_models[default_provider]

    registry = ProviderRegistry(
        default_provider=default_provider,
        default_model=default_model,
    )
    registry.register(GeminiProvider(settings=settings))
    registry.register(OpenAIProvider(settings=settings))
    registry.register(AnthropicProvider(settings=settings))
    registry.register(GroqProvider(settings=settings))
    return registry
