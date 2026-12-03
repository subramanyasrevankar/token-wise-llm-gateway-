"""SQLAlchemy model for unified LLM Gateway request traces and usage."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class GatewayRequest(Base):
    """Persisted LLM gateway request trace with provider, model, usage, cost, and latency."""

    __tablename__ = "gateway_requests"
    __table_args__ = (
        Index("ix_gateway_requests_provider_model", "provider", "model"),
        Index("ix_gateway_requests_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), unique=True, index=True, nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False, default="default")
    user_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    project_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="success")
    original_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    optimized_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    response: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    optimized_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_saved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    savings_percentage: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("0.00")
    )
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0.000000")
    )
    served_from_cache: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cache_type: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    cache_similarity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    cache_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    optimization_applied: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    gateway_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    provider_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fallback_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    quality_degraded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    task_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    complexity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    routing_strategy: Mapped[str | None] = mapped_column(String(32), nullable=True)
    routing_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
