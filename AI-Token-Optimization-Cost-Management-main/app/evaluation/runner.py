"""Benchmark evaluation runner for cost-quality-latency tradeoff analysis."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import uuid4

from sqlalchemy.orm import Session

from app.evaluation.scorer import score_deterministic, score_with_llm_judge
from app.models.evaluation import EvaluationResult, EvaluationRun
from app.providers.registry import ProviderRegistry
from app.providers.types import ChatMessage, LLMRequest


@dataclass(slots=True, frozen=True)
class EvalCase:
    """Single benchmark test case."""

    prompt: str
    expected_output: str | None = None
    expected_keywords: list[str] = field(default_factory=list)
    require_json: bool = False


@dataclass(slots=True, frozen=True)
class ModelComparisonSummary:
    """Aggregated quality, cost, and latency summary for one candidate model."""

    provider: str
    model: str
    cases_evaluated: int
    avg_quality_score: float
    pass_rate: float
    avg_latency_ms: float
    total_cost: Decimal
    meets_threshold: bool


@dataclass(slots=True)
class EvaluationReport:
    """Full persisted evaluation report with routing recommendation."""

    run: EvaluationRun
    comparisons: list[ModelComparisonSummary]


class EvaluationRunner:
    """Executes benchmark cases across candidate models and recommends routing policies."""

    def __init__(self, registry: ProviderRegistry) -> None:
        self._registry = registry

    def run_benchmark(
        self,
        db: Session,
        *,
        name: str,
        task_category: str,
        cases: list[EvalCase],
        candidate_models: list[str],
        quality_threshold: float = 0.7,
        judge_model: str | None = None,
    ) -> EvaluationReport:
        """Run all cases across candidate_models, persist results, and recommend a model."""

        run_id = str(uuid4())
        run = EvaluationRun(
            run_id=run_id,
            name=name,
            task_category=task_category,
            judge_model=judge_model,
            quality_threshold=quality_threshold,
            total_cases=len(cases),
            status="completed",
        )
        db.add(run)
        db.flush()

        total_eval_cost = Decimal("0.000000")
        grouped: dict[tuple[str, str], list[EvaluationResult]] = defaultdict(list)

        judge_provider = None
        if judge_model:
            judge_provider, judge_model = self._registry.resolve(model_id=judge_model)

        for model_spec in candidate_models:
            if ":" in model_spec:
                prov_name, model_id = model_spec.split(":", 1)
                provider = self._registry.get_provider(prov_name)
            else:
                provider, model_id = self._registry.resolve(model_id=model_spec)

            for idx, case in enumerate(cases):
                llm_res = provider.generate(
                    LLMRequest(
                        messages=[ChatMessage(role="user", content=case.prompt)],
                        model=model_id,
                    )
                )
                case_cost = provider.calculate_cost(
                    model_id=model_id,
                    input_tokens=llm_res.usage.input_tokens,
                    output_tokens=llm_res.usage.output_tokens,
                )
                total_eval_cost += case_cost

                if judge_provider is not None and judge_model is not None:
                    score_res = score_with_llm_judge(
                        judge_provider=judge_provider,
                        judge_model=judge_model,
                        prompt=case.prompt,
                        actual_output=llm_res.text,
                        expected_output=case.expected_output,
                        threshold=quality_threshold,
                    )
                    total_eval_cost += score_res.judge_cost
                else:
                    score_res = score_deterministic(
                        actual_output=llm_res.text,
                        expected_output=case.expected_output,
                        expected_keywords=case.expected_keywords or None,
                        require_json=case.require_json,
                        threshold=quality_threshold,
                    )

                row = EvaluationResult(
                    run_id=run_id,
                    case_index=idx,
                    provider=provider.provider_name,
                    model=model_id,
                    prompt=case.prompt,
                    expected_output=case.expected_output,
                    actual_output=llm_res.text,
                    quality_score=score_res.quality_score,
                    passed=score_res.passed,
                    latency_ms=llm_res.latency_ms,
                    estimated_cost=case_cost,
                    scoring_method=score_res.scoring_method,
                    judge_feedback=score_res.feedback,
                )
                db.add(row)
                grouped[(provider.provider_name, model_id)].append(row)

        comparisons: list[ModelComparisonSummary] = []
        for (prov, mod), rows in grouped.items():
            n = len(rows)
            avg_q = round(sum(r.quality_score for r in rows) / n, 4)
            pass_rate = round(sum(1 for r in rows if r.passed) / n, 4)
            avg_lat = round(sum(r.latency_ms for r in rows) / n, 2)
            tot_cost = sum((Decimal(str(r.estimated_cost)) for r in rows), Decimal("0.000000"))
            comparisons.append(
                ModelComparisonSummary(
                    provider=prov,
                    model=mod,
                    cases_evaluated=n,
                    avg_quality_score=avg_q,
                    pass_rate=pass_rate,
                    avg_latency_ms=avg_lat,
                    total_cost=tot_cost,
                    meets_threshold=avg_q >= quality_threshold,
                )
            )

        # Recommend cheapest model that meets quality_threshold; if none meet it, pick highest quality
        qualifying = [c for c in comparisons if c.meets_threshold]
        if qualifying:
            qualifying.sort(key=lambda c: (c.total_cost, -c.avg_quality_score, c.avg_latency_ms))
            winner = qualifying[0]
            reason = (
                f"Recommended {winner.provider}:{winner.model} as cheapest model meeting "
                f"quality threshold {quality_threshold:.2f} "
                f"(avg_quality={winner.avg_quality_score:.2f}, total_cost=${winner.total_cost})."
            )
        elif comparisons:
            comparisons.sort(key=lambda c: (-c.avg_quality_score, c.total_cost))
            winner = comparisons[0]
            reason = (
                f"No candidate met threshold {quality_threshold:.2f}; "
                f"recommended highest-quality model {winner.provider}:{winner.model} "
                f"(avg_quality={winner.avg_quality_score:.2f})."
            )
        else:
            winner = None
            reason = "No models evaluated."

        run.total_eval_cost = total_eval_cost
        if winner is not None:
            run.recommended_provider = winner.provider
            run.recommended_model = winner.model
        run.recommendation_reason = reason

        db.commit()
        db.refresh(run)
        return EvaluationReport(run=run, comparisons=comparisons)
