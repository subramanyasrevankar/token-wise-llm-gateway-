"""SQLAlchemy model for configurable model routing policies."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RoutingPolicy(Base):
    """Persisted routing policy controlling model selection per task category."""

    __tablename__ = "routing_policies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    task_category: Mapped[str] = mapped_column(String(64), nullable=False, default="*", index=True)
    strategy: Mapped[str] = mapped_column(String(32), nullable=False, default="balanced")
    preferred_models: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    fallback_models: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    max_cost_per_request: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    max_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    min_quality_tier: Mapped[str] = mapped_column(String(32), nullable=False, default="economy")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
