"""Core LLM Gateway orchestration service."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import time
from uuid import uuid4

from sqlalchemy.orm import Session

from app.budgets.engine import BudgetEngine, BudgetReservation
from app.cache.manager import CacheManager
from app.cache.types import CacheContext
from app.config.settings import Settings
from app.gateway.schemas import (
    GatewayBudgetInfo,
    GatewayCacheInfo,
    GatewayChatRequest,
    GatewayChatResponse,
    GatewayCost,
    GatewayOptimizationInfo,
    GatewayReliabilityInfo,
    GatewayRoutingAlternative,
    GatewayRoutingInfo,
    GatewayUsage,
)
from app.observability.metrics import MetricsRegistry, get_metrics_registry
from app.observability.redaction import redact_sensitive_text
from app.providers.registry import ProviderRegistry, build_default_registry
from app.providers.types import ChatMessage, LLMRequest
from app.reliability.circuit_breaker import CircuitBreakerRegistry
from app.reliability.executor import ReliableExecutor
from app.reliability.retry import RetryPolicy
from app.repositories.gateway_request_repository import create_gateway_request
from app.repositories.routing_policy_repository import get_matching_routing_policy
from app.routing.analyzer import HeuristicRequestAnalyzer
from app.routing.router import ModelRouter, RoutingDecision, RoutingPolicySpec
from app.services.prompt_optimizer import PromptOptimizerService
from app.utils.prompt_utils import calculate_token_savings


@dataclass(slots=True)
class GatewayService:
    """Orchestrate request IDs, prompt optimization, routing, caching, provider execution, and persistence."""

    settings: Settings
    db: Session
    registry: ProviderRegistry | None = None
    cache_manager: CacheManager | None = None
    optimizer: PromptOptimizerService | None = None
    router: ModelRouter | None = None
    budget_engine: BudgetEngine | None = None
    circuit_breakers: CircuitBreakerRegistry | None = None
    metrics: MetricsRegistry | None = None

    def process_chat(self, payload: GatewayChatRequest) -> GatewayChatResponse:
        """Execute the Core Gateway pipeline for a chat request."""

        start = time.perf_counter()
        request_id = str(uuid4())
        tenant_id = (payload.tenant_id or "default").strip() or "default"

        registry = self.registry or build_default_registry(self.settings)
        cache_manager = self.cache_manager or CacheManager.from_settings(self.settings)
        optimizer = self.optimizer or PromptOptimizerService()
        router = self.router or ModelRouter(registry=registry)
        budget_engine = self.budget_engine or BudgetEngine()
        circuit_breakers = self.circuit_breakers or CircuitBreakerRegistry(
            failure_threshold=self.settings.circuit_breaker_failure_threshold,
            recovery_timeout_seconds=self.settings.circuit_breaker_recovery_seconds,
        )
        metrics = self.metrics or get_metrics_registry()

        messages = self._normalize_messages(payload)
        original_prompt, optimized_prompt, messages_for_llm, optimization_applied = (
            self._apply_prompt_optimization(
                messages=messages,
                optimize=payload.optimize_prompt,
                optimizer=optimizer,
            )
        )

        policy_spec = self._resolve_policy_spec(payload=payload, messages=messages_for_llm)
        decision = router.route(
            messages=messages_for_llm,
            policy=policy_spec,
            explicit_provider=payload.provider,
            explicit_model=payload.model,
        )
        provider = registry.get_provider(decision.provider)
        model_id = decision.model

        original_input_tokens = provider.count_tokens(original_prompt, model=model_id)
        optimized_input_tokens = (
            provider.count_tokens(optimized_prompt, model=model_id)
            if optimization_applied
            else original_input_tokens
        )
        tokens_saved, savings_percentage = calculate_token_savings(
            original_input_tokens, optimized_input_tokens
        )

        cache_context = CacheContext(
            tenant_id=tenant_id,
            user_id=payload.user_id,
            provider=provider.provider_name,
            model=model_id,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
            is_personalized=payload.is_personalized,
            is_sensitive=payload.is_sensitive,
            has_multi_turn_context=len(messages_for_llm) > 1,
        )

        use_exact = payload.use_cache and len(messages_for_llm) == 1
        use_semantic = payload.use_cache and payload.use_semantic_cache and len(messages_for_llm) == 1
        cache_result = cache_manager.lookup(
            optimized_prompt,
            cache_context,
            use_exact=use_exact,
            use_semantic=use_semantic,
        )

        if cache_result.hit and cache_result.response is not None:
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            stored_orig = redact_sensitive_text(
                original_prompt, redact_full=self.settings.redact_prompts_in_logs
            )
            stored_opt = redact_sensitive_text(
                optimized_prompt, redact_full=self.settings.redact_prompts_in_logs
            )
            stored_resp = redact_sensitive_text(
                cache_result.response, redact_full=self.settings.redact_prompts_in_logs
            )
            record = create_gateway_request(
                self.db,
                request_id=request_id,
                tenant_id=tenant_id,
                user_id=payload.user_id,
                project_id=payload.project_id,
                provider=provider.provider_name,
                model=model_id,
                status="success",
                original_prompt=stored_orig,
                optimized_prompt=stored_opt,
                response=stored_resp,
                original_input_tokens=original_input_tokens,
                optimized_input_tokens=optimized_input_tokens,
                tokens_saved=tokens_saved,
                savings_percentage=savings_percentage,
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                estimated_cost=Decimal("0.000000"),
                served_from_cache=True,
                cache_type=cache_result.cache_type,
                cache_similarity_score=cache_result.similarity_score,
                cache_latency_ms=cache_result.latency_ms,
                optimization_applied=optimization_applied,
                latency_ms=latency_ms,
                gateway_latency_ms=latency_ms,
                provider_latency_ms=0.0,
                task_category=decision.task_category,
                complexity_score=decision.complexity_score,
                routing_strategy=decision.strategy,
                routing_reason=decision.routing_reason,
            )
            metrics.record_gateway_request(
                provider=provider.provider_name,
                model=model_id,
                status="success",
                latency_ms=latency_ms,
                input_tokens=0,
                output_tokens=0,
                cost_usd=0.0,
                cache_hit=True,
                cache_type=cache_result.cache_type,
                retry_count=0,
                fallback_used=False,
            )
            return self._build_response(
                record=record,
                response_text=cache_result.response,
                decision=decision,
                usage_estimated=False,
                budget_info=GatewayBudgetInfo(checked=False),
            )

        budget_scopes: list[tuple[str, str]] = [
            ("organization", "default"),
            ("tenant", tenant_id),
            ("provider", provider.provider_name),
            ("model", model_id),
        ]
        if payload.user_id:
            budget_scopes.append(("user", payload.user_id))
        if payload.project_id:
            budget_scopes.append(("project", payload.project_id))

        reservation = budget_engine.check_and_reserve(
            self.db,
            scopes=budget_scopes,
            estimated_cost=decision.estimated_cost,
            request_id=request_id,
        )

        if reservation.model_restricted and payload.model is None:
            model_info = provider.get_model_info(model_id)
            if model_info is not None and model_info.quality_tier in reservation.restricted_tiers:
                restricted_policy = RoutingPolicySpec(
                    name=f"{policy_spec.name}:budget-restricted",
                    strategy="cost_optimized",
                    min_quality_tier="economy",
                    max_cost_per_request=policy_spec.max_cost_per_request,
                )
                decision = router.route(
                    messages=messages_for_llm,
                    policy=restricted_policy,
                )
                provider = registry.get_provider(decision.provider)
                model_id = decision.model

        llm_request = LLMRequest(
            messages=messages_for_llm,
            model=model_id,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
            timeout_seconds=self.settings.provider_timeout_seconds,
            metadata=payload.metadata,
        )

        if payload.fallback_models is not None:
            fallback_chain = payload.fallback_models
        elif policy_spec.fallback_models:
            fallback_chain = list(policy_spec.fallback_models)
        elif payload.model is None:
            fallback_chain = [f"{alt.provider}:{alt.model_id}" for alt in decision.alternatives]
        else:
            fallback_chain = []
        executor = ReliableExecutor(
            registry=registry,
            circuit_breakers=circuit_breakers,
            retry_policy=RetryPolicy(max_retries=self.settings.retry_max_retries),
        )

        try:
            exec_result = executor.execute(
                request=llm_request,
                primary_provider=provider.provider_name,
                fallback_models=fallback_chain,
            )
            llm_response = exec_result.response
        except Exception as exc:
            budget_engine.reconcile(
                self.db,
                reservation=reservation,
                actual_cost=Decimal("0.000000"),
                request_id=request_id,
            )
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            create_gateway_request(
                self.db,
                request_id=request_id,
                tenant_id=tenant_id,
                user_id=payload.user_id,
                project_id=payload.project_id,
                provider=provider.provider_name,
                model=model_id,
                status="error",
                original_prompt=redact_sensitive_text(
                    original_prompt, redact_full=self.settings.redact_prompts_in_logs
                ),
                optimized_prompt=redact_sensitive_text(
                    optimized_prompt, redact_full=self.settings.redact_prompts_in_logs
                ),
                response=None,
                original_input_tokens=original_input_tokens,
                optimized_input_tokens=optimized_input_tokens,
                tokens_saved=tokens_saved,
                savings_percentage=savings_percentage,
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                estimated_cost=Decimal("0.000000"),
                served_from_cache=False,
                optimization_applied=optimization_applied,
                latency_ms=latency_ms,
                gateway_latency_ms=latency_ms,
                task_category=decision.task_category,
                complexity_score=decision.complexity_score,
                routing_strategy=decision.strategy,
                routing_reason=decision.routing_reason,
                error_message=str(exc),
            )
            metrics.record_gateway_request(
                provider=provider.provider_name,
                model=model_id,
                status="error",
                latency_ms=latency_ms,
                input_tokens=0,
                output_tokens=0,
                cost_usd=0.0,
                cache_hit=False,
                cache_type="none",
                retry_count=0,
                fallback_used=False,
            )
            raise

        final_provider = registry.get_provider(exec_result.final_provider)
        estimated_cost = final_provider.calculate_cost(
            model_id=exec_result.final_model,
            input_tokens=llm_response.usage.input_tokens,
            output_tokens=llm_response.usage.output_tokens,
        )
        budget_engine.reconcile(
            self.db,
            reservation=reservation,
            actual_cost=estimated_cost,
            request_id=request_id,
        )

        if use_exact or use_semantic:
            cache_manager.store(
                optimized_prompt,
                llm_response.text,
                cache_context,
                use_exact=use_exact,
                use_semantic=use_semantic,
            )

        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        provider_latency_ms = llm_response.latency_ms
        gateway_latency_ms = round(max(latency_ms - provider_latency_ms, 0.0), 2)

        record = create_gateway_request(
            self.db,
            request_id=request_id,
            tenant_id=tenant_id,
            user_id=payload.user_id,
            project_id=payload.project_id,
            provider=llm_response.provider,
            model=llm_response.model,
            status="success",
            original_prompt=redact_sensitive_text(
                original_prompt, redact_full=self.settings.redact_prompts_in_logs
            ),
            optimized_prompt=redact_sensitive_text(
                optimized_prompt, redact_full=self.settings.redact_prompts_in_logs
            ),
            response=redact_sensitive_text(
                llm_response.text, redact_full=self.settings.redact_prompts_in_logs
            ),
            original_input_tokens=original_input_tokens,
            optimized_input_tokens=optimized_input_tokens,
            tokens_saved=tokens_saved,
            savings_percentage=savings_percentage,
            input_tokens=llm_response.usage.input_tokens,
            output_tokens=llm_response.usage.output_tokens,
            total_tokens=llm_response.usage.total_tokens,
            estimated_cost=estimated_cost,
            served_from_cache=False,
            cache_type="none",
            cache_similarity_score=None,
            cache_latency_ms=cache_result.latency_ms,
            optimization_applied=optimization_applied,
            latency_ms=latency_ms,
            gateway_latency_ms=gateway_latency_ms,
            provider_latency_ms=provider_latency_ms,
            retry_count=exec_result.retry_count,
            fallback_used=exec_result.fallback_used,
            fallback_reason=exec_result.fallback_reason,
            quality_degraded=exec_result.quality_degraded,
            task_category=decision.task_category,
            complexity_score=decision.complexity_score,
            routing_strategy=decision.strategy,
            routing_reason=decision.routing_reason,
        )

        metrics.record_gateway_request(
            provider=llm_response.provider,
            model=llm_response.model,
            status="success",
            latency_ms=latency_ms,
            input_tokens=llm_response.usage.input_tokens,
            output_tokens=llm_response.usage.output_tokens,
            cost_usd=float(estimated_cost),
            cache_hit=False,
            cache_type="none",
            retry_count=exec_result.retry_count,
            fallback_used=exec_result.fallback_used,
        )

        return self._build_response(
            record=record,
            response_text=llm_response.text,
            decision=decision,
            usage_estimated=llm_response.usage.estimated,
            budget_info=GatewayBudgetInfo(
                checked=bool(reservation.budget_ids),
                warnings=reservation.warnings,
                model_restricted=reservation.model_restricted,
                utilization_pct=reservation.max_utilization_pct,
            ),
            reliability_info=GatewayReliabilityInfo(
                retry_count=exec_result.retry_count,
                fallback_used=exec_result.fallback_used,
                fallback_reason=exec_result.fallback_reason,
                quality_degraded=exec_result.quality_degraded,
                final_provider=exec_result.final_provider,
                final_model=exec_result.final_model,
            ),
        )

    def _resolve_policy_spec(
        self,
        *,
        payload: GatewayChatRequest,
        messages: list[ChatMessage],
    ) -> RoutingPolicySpec:
        analysis = HeuristicRequestAnalyzer().analyze(messages)
        db_policy = get_matching_routing_policy(self.db, task_category=analysis.task_category)

        if db_policy is not None:
            return RoutingPolicySpec(
                name=db_policy.name,
                strategy=payload.routing_strategy or db_policy.strategy,  # type: ignore[arg-type]
                preferred_models=tuple(db_policy.preferred_models or ()),
                fallback_models=tuple(db_policy.fallback_models or ()),
                max_cost_per_request=(
                    payload.max_cost
                    if payload.max_cost is not None
                    else (float(db_policy.max_cost_per_request) if db_policy.max_cost_per_request is not None else None)
                ),
                min_quality_tier=payload.min_quality_tier or db_policy.min_quality_tier,  # type: ignore[arg-type]
            )

        return RoutingPolicySpec(
            name="default",
            strategy=payload.routing_strategy or "balanced",
            max_cost_per_request=payload.max_cost,
            min_quality_tier=payload.min_quality_tier or "economy",
        )

    def _normalize_messages(self, payload: GatewayChatRequest) -> list[ChatMessage]:
        if payload.messages:
            return [ChatMessage(role=m.role, content=m.content) for m in payload.messages]
        return [ChatMessage(role="user", content=payload.prompt or "")]

    def _apply_prompt_optimization(
        self,
        *,
        messages: list[ChatMessage],
        optimize: bool,
        optimizer: PromptOptimizerService,
    ) -> tuple[str, str, list[ChatMessage], bool]:
        last_user_idx = next(
            (i for i in range(len(messages) - 1, -1, -1) if messages[i].role == "user"),
            len(messages) - 1,
        )
        original_prompt = messages[last_user_idx].content

        if not optimize:
            return original_prompt, original_prompt, messages, False

        result = optimizer.optimize(original_prompt)
        if result.optimized_prompt == original_prompt:
            return original_prompt, original_prompt, messages, False

        updated_messages = list(messages)
        updated_messages[last_user_idx] = ChatMessage(
            role=messages[last_user_idx].role,
            content=result.optimized_prompt,
        )
        return original_prompt, result.optimized_prompt, updated_messages, True

    def _build_response(
        self,
        *,
        record,
        response_text: str,
        decision: RoutingDecision,
        usage_estimated: bool,
        budget_info: GatewayBudgetInfo | None = None,
        reliability_info: GatewayReliabilityInfo | None = None,
    ) -> GatewayChatResponse:
        return GatewayChatResponse(
            success=True,
            request_id=record.request_id,
            provider=record.provider,
            model=record.model,
            response=response_text,
            usage=GatewayUsage(
                input_tokens=record.input_tokens,
                output_tokens=record.output_tokens,
                total_tokens=record.total_tokens,
                original_input_tokens=record.original_input_tokens,
                optimized_input_tokens=record.optimized_input_tokens,
                tokens_saved=record.tokens_saved,
                savings_percentage=float(record.savings_percentage),
                estimated=usage_estimated,
            ),
            cost=GatewayCost(
                estimated_cost=record.estimated_cost,
                currency="USD",
            ),
            cache=GatewayCacheInfo(
                hit=record.served_from_cache,
                cache_type=record.cache_type,
                similarity_score=record.cache_similarity_score,
                latency_ms=record.cache_latency_ms,
            ),
            optimization=GatewayOptimizationInfo(
                applied=record.optimization_applied,
                original_prompt=record.original_prompt,
                optimized_prompt=record.optimized_prompt,
                tokens_saved=record.tokens_saved,
                savings_percentage=float(record.savings_percentage),
            ),
            routing=GatewayRoutingInfo(
                provider=decision.provider,
                model=decision.model,
                task_category=decision.task_category,
                complexity_score=decision.complexity_score,
                strategy=decision.strategy,
                estimated_cost=decision.estimated_cost,
                routing_reason=decision.routing_reason,
                policy_name=decision.policy_name,
                alternatives=[
                    GatewayRoutingAlternative(
                        provider=alt.provider,
                        model_id=alt.model_id,
                        quality_tier=alt.quality_tier,
                        estimated_cost=alt.estimated_cost,
                        score=alt.score,
                    )
                    for alt in decision.alternatives
                ],
            ),
            budget=budget_info or GatewayBudgetInfo(checked=False),
            reliability=reliability_info or GatewayReliabilityInfo(
                final_provider=record.provider,
                final_model=record.model,
            ),
            latency_ms=record.latency_ms,
            created_at=record.created_at,
        )
