"""Abstract base interface for all LLM provider adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from decimal import Decimal

from app.providers.types import (
    LLMRequest,
    LLMResponse,
    ModelInfo,
    ProviderHealth,
)
from app.utils.cost_utils import calculate_estimated_cost


class BaseLLMProvider(ABC):
    """Provider-independent interface that all LLM adapters must implement."""

    provider_name: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when required credentials/configuration are present."""

    @abstractmethod
    def list_models(self) -> list[ModelInfo]:
        """Return all models supported by this provider."""

    def get_model_info(self, model_id: str) -> ModelInfo | None:
        """Return ModelInfo for a given model_id if supported by this provider."""

        for model in self.list_models():
            if model.model_id == model_id:
                return model
        return None

    @abstractmethod
    def generate(self, request: LLMRequest) -> LLMResponse:
        """Execute a synchronous text generation request."""

    @abstractmethod
    def stream(self, request: LLMRequest) -> Iterator[str]:
        """Stream text chunks for a generation request."""

    @abstractmethod
    def count_tokens(self, text: str, model: str | None = None) -> int:
        """Count or estimate tokens for the given text."""

    def calculate_cost(
        self,
        *,
        model_id: str,
        input_tokens: int,
        output_tokens: int,
    ) -> Decimal:
        """Calculate estimated USD cost using the model's configured per-million pricing."""

        model_info = self.get_model_info(model_id)
        if model_info is None:
            return Decimal("0.000000")

        return calculate_estimated_cost(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            input_cost_per_million_tokens=model_info.input_cost_per_million,
            output_cost_per_million_tokens=model_info.output_cost_per_million,
        )

    @abstractmethod
    def health_check(self) -> ProviderHealth:
        """Check whether the provider is configured and reachable."""
