"""FastAPI routes for quality-aware evaluation benchmarks and model comparison."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.evaluation.runner import EvalCase, EvaluationRunner
from app.models.evaluation import EvaluationResult, EvaluationRun
from app.providers.registry import ProviderRegistry
from app.routes.gateway import get_provider_registry

router = APIRouter(prefix="/api/v1/evaluations", tags=["Evaluations"])


class EvalCaseInput(BaseModel):
    """Single benchmark test case in an evaluation request."""

    prompt: str = Field(..., min_length=1)
    expected_output: str | None = None
    expected_keywords: list[str] = Field(default_factory=list)
    require_json: bool = False


class EvaluationCreateRequest(BaseModel):
    """Request payload for POST /api/v1/evaluations."""

    name: str = Field(..., min_length=1, max_length=128)
    task_category: str = Field(default="simple_qa", max_length=64)
    candidate_models: list[str] = Field(..., min_length=1)
    cases: list[EvalCaseInput] = Field(..., min_length=1)
    quality_threshold: float = Field(default=0.7, ge=0.0, le=1.0)
    judge_model: str | None = None


class ModelComparisonItem(BaseModel):
    """Per-model cost, quality, and latency comparison."""

    provider: str
    model: str
    cases_evaluated: int
    avg_quality_score: float
    pass_rate: float
    avg_latency_ms: float
    total_cost: Decimal
    meets_threshold: bool


class EvaluationRunSummary(BaseModel):
    """Summary of an evaluation run."""

    model_config = ConfigDict(from_attributes=True)

    run_id: str
    name: str
    task_category: str
    judge_model: str | None
    quality_threshold: float
    total_cases: int
    status: str
    recommended_provider: str | None
    recommended_model: str | None
    recommendation_reason: str | None
    total_eval_cost: Decimal
    created_at: datetime


class EvaluationResultItem(BaseModel):
    """Individual case result inside an evaluation run."""

    model_config = ConfigDict(from_attributes=True)

    case_index: int
    provider: str
    model: str
    prompt: str
    expected_output: str | None
    actual_output: str
    quality_score: float
    passed: bool
    latency_ms: float
    estimated_cost: Decimal
    scoring_method: str
    judge_feedback: str | None


class EvaluationRunResponse(BaseModel):
    """Full evaluation report returned by POST /api/v1/evaluations and GET /{run_id}."""

    run: EvaluationRunSummary
    comparisons: list[ModelComparisonItem]
    results: list[EvaluationResultItem]


class EvaluationListResponse(BaseModel):
    """List of past evaluation runs."""

    runs: list[EvaluationRunSummary]


@router.post("", response_model=EvaluationRunResponse, status_code=status.HTTP_201_CREATED)
def run_evaluation(
    payload: EvaluationCreateRequest,
    db: Session = Depends(get_db),
    registry: ProviderRegistry = Depends(get_provider_registry),
) -> EvaluationRunResponse:
    """Execute a benchmark evaluation across candidate models and recommend a routing target."""

    runner = EvaluationRunner(registry=registry)
    cases = [
        EvalCase(
            prompt=c.prompt,
            expected_output=c.expected_output,
            expected_keywords=c.expected_keywords,
            require_json=c.require_json,
        )
        for c in payload.cases
    ]
    report = runner.run_benchmark(
        db,
        name=payload.name,
        task_category=payload.task_category,
        cases=cases,
        candidate_models=payload.candidate_models,
        quality_threshold=payload.quality_threshold,
        judge_model=payload.judge_model,
    )

    results = (
        db.query(EvaluationResult)
        .filter(EvaluationResult.run_id == report.run.run_id)
        .order_by(EvaluationResult.id.asc())
        .all()
    )

    return EvaluationRunResponse(
        run=EvaluationRunSummary.model_validate(report.run),
        comparisons=[
            ModelComparisonItem(
                provider=c.provider,
                model=c.model,
                cases_evaluated=c.cases_evaluated,
                avg_quality_score=c.avg_quality_score,
                pass_rate=c.pass_rate,
                avg_latency_ms=c.avg_latency_ms,
                total_cost=c.total_cost,
                meets_threshold=c.meets_threshold,
            )
            for c in report.comparisons
        ],
        results=[EvaluationResultItem.model_validate(r) for r in results],
    )


@router.get("", response_model=EvaluationListResponse)
def list_evaluations(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> EvaluationListResponse:
    """List past evaluation runs ordered by newest first."""

    rows = (
        db.query(EvaluationRun)
        .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
        .limit(limit)
        .all()
    )
    return EvaluationListResponse(runs=[EvaluationRunSummary.model_validate(r) for r in rows])


@router.get("/{run_id}", response_model=EvaluationRunResponse)
def get_evaluation_detail(run_id: str, db: Session = Depends(get_db)) -> EvaluationRunResponse:
    """Return a single evaluation run with per-model comparisons and case results."""

    run = db.query(EvaluationRun).filter(EvaluationRun.run_id == run_id).first()
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation run not found.")

    results = (
        db.query(EvaluationResult)
        .filter(EvaluationResult.run_id == run_id)
        .order_by(EvaluationResult.id.asc())
        .all()
    )

    from collections import defaultdict

    grouped: dict[tuple[str, str], list[EvaluationResult]] = defaultdict(list)
    for r in results:
        grouped[(r.provider, r.model)].append(r)

    comparisons = []
    for (prov, mod), group in grouped.items():
        n = len(group)
        avg_q = round(sum(x.quality_score for x in group) / n, 4)
        comparisons.append(
            ModelComparisonItem(
                provider=prov,
                model=mod,
                cases_evaluated=n,
                avg_quality_score=avg_q,
                pass_rate=round(sum(1 for x in group if x.passed) / n, 4),
                avg_latency_ms=round(sum(x.latency_ms for x in group) / n, 2),
                total_cost=sum((Decimal(str(x.estimated_cost)) for x in group), Decimal("0.000000")),
                meets_threshold=avg_q >= run.quality_threshold,
            )
        )

    return EvaluationRunResponse(
        run=EvaluationRunSummary.model_validate(run),
        comparisons=comparisons,
        results=[EvaluationResultItem.model_validate(r) for r in results],
    )
