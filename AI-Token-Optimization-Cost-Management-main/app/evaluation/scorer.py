"""Deterministic and optional LLM-as-judge quality scorers."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
import re

from app.providers.base import BaseLLMProvider
from app.providers.types import ChatMessage, LLMRequest


@dataclass(slots=True, frozen=True)
class ScoreResult:
    """Result of scoring a single model output."""

    quality_score: float
    passed: bool
    scoring_method: str
    feedback: str | None = None
    judge_cost: Decimal = Decimal("0.000000")


def score_deterministic(
    *,
    actual_output: str,
    expected_output: str | None = None,
    expected_keywords: list[str] | None = None,
    require_json: bool = False,
    threshold: float = 0.7,
) -> ScoreResult:
    """Score an output deterministically using exact, keyword, JSON, or token-overlap checks."""

    cleaned = actual_output.strip()
    if not cleaned:
        return ScoreResult(
            quality_score=0.0,
            passed=False,
            scoring_method="deterministic",
            feedback="Empty output",
        )

    if require_json:
        try:
            json.loads(cleaned)
            return ScoreResult(
                quality_score=1.0,
                passed=True,
                scoring_method="deterministic",
                feedback="Valid JSON output",
            )
        except ValueError as exc:
            return ScoreResult(
                quality_score=0.0,
                passed=False,
                scoring_method="deterministic",
                feedback=f"Invalid JSON: {exc}",
            )

    if expected_keywords:
        lowered = cleaned.lower()
        matched = sum(1 for kw in expected_keywords if kw.lower() in lowered)
        score = round(matched / len(expected_keywords), 4)
        return ScoreResult(
            quality_score=score,
            passed=score >= threshold,
            scoring_method="deterministic",
            feedback=f"Matched {matched}/{len(expected_keywords)} keywords",
        )

    if expected_output is not None:
        norm_actual = " ".join(cleaned.lower().split())
        norm_expected = " ".join(expected_output.strip().lower().split())
        if norm_actual == norm_expected:
            return ScoreResult(
                quality_score=1.0,
                passed=True,
                scoring_method="deterministic",
                feedback="Exact match",
            )
        actual_tokens = set(re.findall(r"[a-z0-9]+", norm_actual))
        expected_tokens = set(re.findall(r"[a-z0-9]+", norm_expected))
        if not expected_tokens:
            return ScoreResult(quality_score=0.0, passed=False, scoring_method="deterministic")
        overlap = len(actual_tokens & expected_tokens) / len(expected_tokens)
        score = round(overlap, 4)
        return ScoreResult(
            quality_score=score,
            passed=score >= threshold,
            scoring_method="deterministic",
            feedback=f"Token recall={score:.2f}",
        )

    return ScoreResult(
        quality_score=1.0,
        passed=True,
        scoring_method="deterministic",
        feedback="Non-empty output",
    )


def score_with_llm_judge(
    *,
    judge_provider: BaseLLMProvider,
    judge_model: str,
    prompt: str,
    actual_output: str,
    expected_output: str | None = None,
    threshold: float = 0.7,
) -> ScoreResult:
    """Evaluate output quality using a structured LLM-as-judge JSON rubric."""

    rubric = (
        "You are a strict AI response evaluator. Score the response from 0.0 to 1.0.\n"
        'Respond ONLY with JSON: {"score": <float 0..1>, "reason": "<short reason>"}.\n\n'
        f"Prompt: {prompt}\n"
        f"Expected reference: {expected_output or 'N/A'}\n"
        f"Model response: {actual_output}"
    )

    try:
        llm_res = judge_provider.generate(
            LLMRequest(
                messages=[ChatMessage(role="user", content=rubric)],
                model=judge_model,
                temperature=0.0,
            )
        )
        cost = judge_provider.calculate_cost(
            model_id=judge_model,
            input_tokens=llm_res.usage.input_tokens,
            output_tokens=llm_res.usage.output_tokens,
        )
        parsed = json.loads(llm_res.text)
        score = round(min(max(float(parsed["score"]), 0.0), 1.0), 4)
        reason = str(parsed.get("reason", ""))
        return ScoreResult(
            quality_score=score,
            passed=score >= threshold,
            scoring_method="llm_judge",
            feedback=reason,
            judge_cost=cost,
        )
    except Exception as exc:
        return ScoreResult(
            quality_score=0.0,
            passed=False,
            scoring_method="llm_judge",
            feedback=f"Judge evaluation error: {exc}",
        )
