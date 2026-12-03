"""SQLAlchemy models for AI FinOps budgets and policy decision history."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Budget(Base):
    """Configurable spending budget at org, tenant, user, project, provider, or model level."""

    __tablename__ = "budgets"
    __table_args__ = (
        Index("ix_budgets_scope", "scope_type", "scope_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False, default="tenant")
    scope_id: Mapped[str] = mapped_column(String(128), nullable=False, default="default")
    period_type: Mapped[str] = mapped_column(String(16), nullable=False, default="monthly")
    limit_amount: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    used_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0.000000")
    )
    reserved_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0.000000")
    )
    warning_threshold_pct: Mapped[float] = mapped_column(Float, nullable=False, default=80.0)
    restriction_threshold_pct: Mapped[float] = mapped_column(Float, nullable=False, default=95.0)
    hard_limit_pct: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    enforcement_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="hard")
    restrict_expensive_models: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    restricted_tiers: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=lambda: ["flagship"]
    )
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    events: Mapped[list["BudgetEvent"]] = relationship(
        back_populates="budget",
        cascade="all, delete-orphan",
        order_by="BudgetEvent.created_at.desc()",
    )


class BudgetEvent(Base):
    """Audit log of budget policy decisions, warnings, blocks, and cost reconciliations."""

    __tablename__ = "budget_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    budget_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("budgets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    request_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    estimated_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0.000000")
    )
    actual_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0.000000")
    )
    usage_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    budget: Mapped[Budget] = relationship(back_populates="events")
