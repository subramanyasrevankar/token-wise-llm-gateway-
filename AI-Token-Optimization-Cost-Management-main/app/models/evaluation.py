"""SQLAlchemy models for quality-aware evaluation runs and results."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class EvaluationRun(Base):
    """Benchmark evaluation run comparing candidate models on quality, cost, and latency."""

    __tablename__ = "gateway_evaluation_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    task_category: Mapped[str] = mapped_column(String(64), nullable=False, default="simple_qa")
    judge_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    quality_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.7)
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    recommended_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recommended_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    recommendation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_eval_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0.000000")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    results: Mapped[list["EvaluationResult"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="EvaluationResult.id.asc()",
    )


class EvaluationResult(Base):
    """Single model evaluation result for a benchmark test case."""

    __tablename__ = "gateway_evaluation_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("gateway_evaluation_runs.run_id", ondelete="CASCADE"), nullable=False, index=True
    )
    case_index: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    expected_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    actual_output: Mapped[str] = mapped_column(Text, nullable=False, default="")
    quality_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    estimated_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0.000000")
    )
    scoring_method: Mapped[str] = mapped_column(String(32), nullable=False, default="deterministic")
    judge_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    run: Mapped[EvaluationRun] = relationship(back_populates="results")
