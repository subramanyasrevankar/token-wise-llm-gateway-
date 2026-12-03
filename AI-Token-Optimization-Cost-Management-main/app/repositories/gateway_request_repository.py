"""Repository helpers for persisting and querying GatewayRequest records."""

from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.gateway_request import GatewayRequest


def create_gateway_request(
    db: Session,
    *,
    request_id: str,
    tenant_id: str = "default",
    user_id: str | None = None,
    project_id: str | None = None,
    provider: str,
    model: str,
    status: str,
    original_prompt: str,
    optimized_prompt: str,
    response: str | None,
    original_input_tokens: int,
    optimized_input_tokens: int,
    tokens_saved: int,
    savings_percentage: Decimal,
    input_tokens: int,
    output_tokens: int,
    total_tokens: int,
    estimated_cost: Decimal,
    served_from_cache: bool,
    cache_type: str = "none",
    cache_similarity_score: float | None = None,
    cache_latency_ms: float = 0.0,
    optimization_applied: bool,
    latency_ms: float,
    gateway_latency_ms: float = 0.0,
    provider_latency_ms: float = 0.0,
    retry_count: int = 0,
    fallback_used: bool = False,
    fallback_reason: str | None = None,
    quality_degraded: bool = False,
    task_category: str | None = None,
    complexity_score: float | None = None,
    routing_strategy: str | None = None,
    routing_reason: str | None = None,
    error_message: str | None = None,
) -> GatewayRequest:
    """Persist a gateway request trace and return the refreshed ORM row."""

    record = GatewayRequest(
        request_id=request_id,
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        provider=provider,
        model=model,
        status=status,
        original_prompt=original_prompt,
        optimized_prompt=optimized_prompt,
        response=response,
        original_input_tokens=original_input_tokens,
        optimized_input_tokens=optimized_input_tokens,
        tokens_saved=tokens_saved,
        savings_percentage=savings_percentage,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        estimated_cost=estimated_cost,
        served_from_cache=served_from_cache,
        cache_type=cache_type,
        cache_similarity_score=cache_similarity_score,
        cache_latency_ms=cache_latency_ms,
        optimization_applied=optimization_applied,
        latency_ms=latency_ms,
        gateway_latency_ms=gateway_latency_ms,
        provider_latency_ms=provider_latency_ms,
        retry_count=retry_count,
        fallback_used=fallback_used,
        fallback_reason=fallback_reason,
        quality_degraded=quality_degraded,
        task_category=task_category,
        complexity_score=complexity_score,
        routing_strategy=routing_strategy,
        routing_reason=routing_reason,
        error_message=error_message,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def get_gateway_request_by_request_id(db: Session, request_id: str) -> GatewayRequest | None:
    """Fetch a single gateway request by its public UUID request_id."""

    return db.query(GatewayRequest).filter(GatewayRequest.request_id == request_id).first()
