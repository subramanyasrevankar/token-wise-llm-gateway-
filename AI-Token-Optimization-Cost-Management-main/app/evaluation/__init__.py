"""Quality-aware optimization and evaluation package."""

from app.evaluation.runner import (
    EvalCase,
    EvaluationReport,
    EvaluationRunner,
    ModelComparisonSummary,
)
from app.evaluation.scorer import (
    ScoreResult,
    score_deterministic,
    score_with_llm_judge,
)

__all__ = [
    "EvalCase",
    "EvaluationReport",
    "EvaluationRunner",
    "ModelComparisonSummary",
    "ScoreResult",
    "score_deterministic",
    "score_with_llm_judge",
]
