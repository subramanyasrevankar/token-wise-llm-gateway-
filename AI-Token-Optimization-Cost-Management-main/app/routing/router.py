"""Intelligent model routing engine with explainable candidate selection."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from app.providers.exceptions import ProviderUnavailableError
from app.providers.registry import ProviderRegistry
from app.providers.types import ChatMessage, ModelInfo
from app.routing.analyzer import HeuristicRequestAnalyzer, RequestAnalysis, RequestAnalyzer
from app.utils.cost_utils import calculate_estimated_cost

RoutingStrategy = Literal["balanced", "cost_optimized", "quality_first", "latency_first"]
QualityTier = Literal["economy", "standard", "flagship"]

_TIER_RANK: dict[str, int] = {
    "economy": 1,
    "standard": 2,
    "flagship": 3,
}

# Approximate relative latency rank (lower is faster) by quality tier
_TIER_LATENCY_SCORE: dict[str, float] = {
    "economy": 0.1,
    "standard": 0.35,
    "flagship": 0.75,
}


@dataclass(slots=True, frozen=True)
class CandidateEvaluation:
    """Evaluated candidate model with estimated cost and routing score."""

    provider: str
    model_id: str
    quality_tier: str
    estimated_cost: Decimal
    score: float
    eligible: bool
    exclusion_reason: str | None = None


@dataclass(slots=True, frozen=True)
class RoutingPolicySpec:
    """In-memory representation of a routing policy used by ModelRouter."""

    name: str = "default"
    strategy: RoutingStrategy = "balanced"
    preferred_models: tuple[str, ...] = ()
    fallback_models: tuple[str, ...] = ()
    max_cost_per_request: float | None = None
    min_quality_tier: QualityTier = "economy"


@dataclass(slots=True, frozen=True)
class RoutingDecision:
    """Complete explainable routing decision returned by ModelRouter."""

    provider: str
    model: str
    task_category: str
    complexity_score: float
    strategy: str
    estimated_cost: Decimal
    routing_reason: str
    policy_name: str
    alternatives: list[CandidateEvaluation] = field(default_factory=list)


class ModelRouter:
    """Selects the optimal configured model based on complexity, cost, quality, and policy."""

    def __init__(
        self,
        registry: ProviderRegistry,
        analyzer: RequestAnalyzer | None = None,
    ) -> None:
        self._registry = registry
        self._analyzer = analyzer or HeuristicRequestAnalyzer()

    def route(
        self,
        *,
        messages: list[ChatMessage],
        policy: RoutingPolicySpec | None = None,
        explicit_provider: str | None = None,
        explicit_model: str | None = None,
    ) -> RoutingDecision:
        """Analyze the request, evaluate eligible candidates, and select a model."""

        analysis = self._analyzer.analyze(messages)
        active_policy = policy or RoutingPolicySpec()

        # Respect explicit model/provider overrides while still returning full analysis metadata
        if explicit_model is not None or explicit_provider is not None:
            provider, model_id = self._registry.resolve(
                provider_name=explicit_provider,
                model_id=explicit_model,
            )
            model_info = provider.get_model_info(model_id)
            est_cost = (
                calculate_estimated_cost(
                    input_tokens=analysis.input_tokens,
                    output_tokens=analysis.estimated_output_tokens,
                    input_cost_per_million_tokens=model_info.input_cost_per_million,
                    output_cost_per_million_tokens=model_info.output_cost_per_million,
                )
                if model_info is not None
                else Decimal("0.000000")
            )
            return RoutingDecision(
                provider=provider.provider_name,
                model=model_id,
                task_category=analysis.task_category,
                complexity_score=analysis.complexity_score,
                strategy="explicit_override",
                estimated_cost=est_cost,
                routing_reason=f"Explicit override selected {provider.provider_name}:{model_id}.",
                policy_name=active_policy.name,
                alternatives=[],
            )

        candidates = self._gather_candidates()
        if not candidates:
            raise ProviderUnavailableError("No configured LLM providers/models are available for routing.")

        min_tier_rank = self._required_tier_rank(analysis, active_policy)
        evaluations = [
            self._evaluate_candidate(
                model=model,
                analysis=analysis,
                policy=active_policy,
                min_tier_rank=min_tier_rank,
            )
            for model in candidates
        ]

        eligible = [ev for ev in evaluations if ev.eligible]
        if not eligible:
            # Graceful fallback: relax cost/tier filter and pick cheapest configured candidate
            eligible = sorted(evaluations, key=lambda ev: ev.estimated_cost)
            winner = eligible[0]
            reason = (
                f"No candidate met all policy constraints (min_tier={active_policy.min_quality_tier}, "
                f"max_cost={active_policy.max_cost_per_request}); fell back to cheapest configured "
                f"model {winner.provider}:{winner.model_id}."
            )
        else:
            eligible.sort(key=lambda ev: ev.score, reverse=True)
            winner = eligible[0]
            reason = self._explain_choice(winner=winner, analysis=analysis, policy=active_policy)

        alternatives = [ev for ev in eligible if ev.model_id != winner.model_id][:3]

        return RoutingDecision(
            provider=winner.provider,
            model=winner.model_id,
            task_category=analysis.task_category,
            complexity_score=analysis.complexity_score,
            strategy=active_policy.strategy,
            estimated_cost=winner.estimated_cost,
            routing_reason=reason,
            policy_name=active_policy.name,
            alternatives=alternatives,
        )

    def _gather_candidates(self) -> list[ModelInfo]:
        configured_models = self._registry.list_models(only_configured=True)
        if configured_models:
            return configured_models
        return []

    def _required_tier_rank(
        self,
        analysis: RequestAnalysis,
        policy: RoutingPolicySpec,
    ) -> int:
        policy_rank = _TIER_RANK.get(policy.min_quality_tier, 1)
        if policy.strategy == "cost_optimized":
            return policy_rank
        if analysis.complexity_score >= 0.78:
            return max(policy_rank, _TIER_RANK["flagship"])
        if analysis.complexity_score >= 0.50:
            return max(policy_rank, _TIER_RANK["standard"])
        return policy_rank

    def _evaluate_candidate(
        self,
        *,
        model: ModelInfo,
        analysis: RequestAnalysis,
        policy: RoutingPolicySpec,
        min_tier_rank: int,
    ) -> CandidateEvaluation:
        est_cost = calculate_estimated_cost(
            input_tokens=analysis.input_tokens,
            output_tokens=analysis.estimated_output_tokens,
            input_cost_per_million_tokens=model.input_cost_per_million,
            output_cost_per_million_tokens=model.output_cost_per_million,
        )

        tier_rank = _TIER_RANK.get(model.quality_tier, 2)
        if tier_rank < min_tier_rank:
            return CandidateEvaluation(
                provider=model.provider,
                model_id=model.model_id,
                quality_tier=model.quality_tier,
                estimated_cost=est_cost,
                score=-1.0,
                eligible=False,
                exclusion_reason=f"quality_tier '{model.quality_tier}' below required rank",
            )

        if policy.max_cost_per_request is not None and float(est_cost) > policy.max_cost_per_request:
            return CandidateEvaluation(
                provider=model.provider,
                model_id=model.model_id,
                quality_tier=model.quality_tier,
                estimated_cost=est_cost,
                score=-1.0,
                eligible=False,
                exclusion_reason=f"estimated_cost ${est_cost} exceeds max_cost ${policy.max_cost_per_request}",
            )

        cost_float = float(est_cost)
        # Normalize cost penalty (0..1)
        cost_score = 1.0 / (1.0 + cost_float * 1000.0)
        quality_score = tier_rank / 3.0
        latency_score = 1.0 - _TIER_LATENCY_SCORE.get(model.quality_tier, 0.35)

        if policy.strategy == "cost_optimized":
            score = cost_score * 0.70 + quality_score * 0.15 + latency_score * 0.15
        elif policy.strategy == "quality_first":
            score = quality_score * 0.70 + cost_score * 0.15 + latency_score * 0.15
        elif policy.strategy == "latency_first":
            score = latency_score * 0.65 + cost_score * 0.25 + quality_score * 0.10
        else:  # balanced
            score = cost_score * 0.45 + quality_score * 0.35 + latency_score * 0.20

        # Boost preferred models listed in policy
        qualified_id = f"{model.provider}:{model.model_id}"
        if model.model_id in policy.preferred_models or qualified_id in policy.preferred_models:
            score += 0.25

        return CandidateEvaluation(
            provider=model.provider,
            model_id=model.model_id,
            quality_tier=model.quality_tier,
            estimated_cost=est_cost,
            score=round(score, 4),
            eligible=True,
        )

    def _explain_choice(
        self,
        *,
        winner: CandidateEvaluation,
        analysis: RequestAnalysis,
        policy: RoutingPolicySpec,
    ) -> str:
        return (
            f"Selected {winner.provider}:{winner.model_id} (tier={winner.quality_tier}) for "
            f"task='{analysis.task_category}' (complexity={analysis.complexity_score:.2f}) "
            f"using strategy='{policy.strategy}' (est_cost=${winner.estimated_cost})."
        )
