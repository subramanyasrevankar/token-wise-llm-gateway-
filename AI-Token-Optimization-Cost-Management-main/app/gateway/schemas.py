"""Standardized Pydantic schemas for the /api/v1/gateway endpoints."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class GatewayMessage(BaseModel):
    """Single message in a gateway chat request."""

    role: Literal["system", "user", "assistant"] = Field(..., description="Message role")
    content: str = Field(..., min_length=1, description="Message text content")


class GatewayChatRequest(BaseModel):
    """Standardized request schema for POST /api/v1/gateway/chat."""

    prompt: str | None = Field(default=None, description="Convenience single-turn prompt")
    messages: list[GatewayMessage] | None = Field(
        default=None, description="Structured multi-message conversation payload"
    )
    provider: str | None = Field(default=None, description="Optional explicit provider override")
    model: str | None = Field(default=None, description="Optional explicit model override")
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=65536)
    routing_strategy: Literal["balanced", "cost_optimized", "quality_first", "latency_first"] | None = Field(
        default=None, description="Optional routing strategy override"
    )
    max_cost: float | None = Field(default=None, ge=0.0, description="Optional max estimated USD cost per request")
    min_quality_tier: Literal["economy", "standard", "flagship"] | None = Field(
        default=None, description="Optional minimum quality tier"
    )
    fallback_models: list[str] | None = Field(
        default=None, description="Optional ordered fallback models (e.g. ['openai:gpt-4o-mini'])"
    )
    optimize_prompt: bool = Field(default=True, description="Enable conservative prompt optimization")
    use_cache: bool = Field(default=True, description="Enable exact-match cache lookup and store")
    use_semantic_cache: bool = Field(default=True, description="Enable semantic similarity cache lookup and store")
    tenant_id: str | None = Field(default=None, description="Tenant scope for cache and isolation")
    user_id: str | None = Field(default=None, description="User scope for personalized cache isolation")
    project_id: str | None = Field(default=None, description="Project scope for FinOps budget attribution")
    is_personalized: bool = Field(default=False, description="Whether response is user-personalized")
    is_sensitive: bool = Field(default=False, description="Whether request contains sensitive data")
    metadata: dict[str, str] = Field(default_factory=dict, description="Optional request metadata")

    @model_validator(mode="after")
    def validate_input_present(self) -> "GatewayChatRequest":
        has_prompt = bool(self.prompt and self.prompt.strip())
        has_messages = bool(self.messages and len(self.messages) > 0)
        if not has_prompt and not has_messages:
            raise ValueError("Either 'prompt' or non-empty 'messages' must be provided.")
        if self.prompt is not None:
            self.prompt = self.prompt.strip()
        return self


class GatewayUsage(BaseModel):
    """Token accounting for a gateway request."""

    input_tokens: int
    output_tokens: int
    total_tokens: int
    original_input_tokens: int
    optimized_input_tokens: int
    tokens_saved: int
    savings_percentage: float
    estimated: bool = False


class GatewayCost(BaseModel):
    """Cost accounting for a gateway request."""

    estimated_cost: Decimal
    currency: str = "USD"


class GatewayCacheInfo(BaseModel):
    """Cache lookup metadata for a gateway request."""

    hit: bool
    cache_type: Literal["exact", "semantic", "none"] = "none"
    similarity_score: float | None = None
    latency_ms: float = 0.0


class GatewayOptimizationInfo(BaseModel):
    """Prompt optimization metadata for a gateway request."""

    applied: bool
    original_prompt: str
    optimized_prompt: str
    tokens_saved: int
    savings_percentage: float


class GatewayRoutingAlternative(BaseModel):
    """Alternative candidate model considered by the router."""

    provider: str
    model_id: str
    quality_tier: str
    estimated_cost: Decimal
    score: float


class GatewayRoutingInfo(BaseModel):
    """Explainable routing decision metadata returned by the gateway."""

    provider: str
    model: str
    task_category: str
    complexity_score: float
    strategy: str
    estimated_cost: Decimal
    routing_reason: str
    policy_name: str
    alternatives: list[GatewayRoutingAlternative] = Field(default_factory=list)


class GatewayBudgetInfo(BaseModel):
    """FinOps budget enforcement metadata for a gateway request."""

    checked: bool = True
    warnings: list[str] = Field(default_factory=list)
    model_restricted: bool = False
    utilization_pct: float = 0.0


class GatewayReliabilityInfo(BaseModel):
    """Reliability, retry, and fallback metadata for a gateway request."""

    retry_count: int = 0
    fallback_used: bool = False
    fallback_reason: str | None = None
    quality_degraded: bool = False
    final_provider: str = ""
    final_model: str = ""


class GatewayChatResponse(BaseModel):
    """Standardized response schema for POST /api/v1/gateway/chat."""

    success: bool = True
    request_id: str
    provider: str
    model: str
    response: str
    usage: GatewayUsage
    cost: GatewayCost
    cache: GatewayCacheInfo
    optimization: GatewayOptimizationInfo
    routing: GatewayRoutingInfo
    budget: GatewayBudgetInfo = Field(default_factory=GatewayBudgetInfo)
    reliability: GatewayReliabilityInfo = Field(default_factory=GatewayReliabilityInfo)
    latency_ms: float
    created_at: datetime


class GatewayModelItem(BaseModel):
    """Public model catalog item returned by GET /api/v1/gateway/models."""

    provider: str
    model_id: str
    display_name: str
    input_cost_per_million: float
    output_cost_per_million: float
    context_window: int
    supports_streaming: bool
    quality_tier: str
    configured: bool


class GatewayModelsResponse(BaseModel):
    """Response schema for GET /api/v1/gateway/models."""

    models: list[GatewayModelItem]
    default_provider: str
    default_model: str
