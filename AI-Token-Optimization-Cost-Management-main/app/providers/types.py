"""Standardized data structures for provider-independent LLM communication."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal


@dataclass(slots=True, frozen=True)
class ChatMessage:
    """Single message in a standardized LLM conversation."""

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(slots=True, frozen=True)
class ModelInfo:
    """Metadata and pricing configuration for a supported LLM model."""

    provider: str
    model_id: str
    display_name: str
    input_cost_per_million: float
    output_cost_per_million: float
    context_window: int = 128_000
    supports_streaming: bool = True
    quality_tier: Literal["economy", "standard", "flagship"] = "standard"


@dataclass(slots=True)
class LLMRequest:
    """Provider-independent generation request."""

    messages: list[ChatMessage]
    model: str
    temperature: float | None = None
    max_tokens: int | None = None
    timeout_seconds: float = 30.0
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class TokenUsage:
    """Token counts extracted from or estimated for an LLM call."""

    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated: bool = False


@dataclass(slots=True)
class LLMResponse:
    """Provider-independent generation response."""

    text: str
    provider: str
    model: str
    usage: TokenUsage
    latency_ms: float = 0.0
    finish_reason: str | None = None


@dataclass(slots=True)
class ProviderHealth:
    """Health status snapshot for an LLM provider."""

    provider: str
    configured: bool
    healthy: bool
    detail: str = ""
    latency_ms: float | None = None
