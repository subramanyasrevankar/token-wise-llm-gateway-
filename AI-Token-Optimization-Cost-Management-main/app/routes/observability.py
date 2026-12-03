"""FastAPI routes for Prometheus metrics, FinOps overview analytics, and Request Explorer."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.auth.security import AuthContext, get_auth_context
from app.db.database import get_db
from app.models.gateway_request import GatewayRequest
from app.observability.metrics import get_metrics_registry
from app.reliability.circuit_breaker import CircuitBreakerRegistry
from app.repositories.gateway_request_repository import get_gateway_request_by_request_id
from app.routes.gateway import get_circuit_breaker_registry

router = APIRouter(tags=["Observability & Analytics v1"])


class TimeSeriesPoint(BaseModel):
    """Daily aggregated metric bucket for dashboard charts."""

    date: str
    requests: int
    tokens: int
    cost: Decimal


class OverviewAnalyticsResponse(BaseModel):
    """Aggregated AI FinOps overview metrics."""

    total_requests: int
    total_tokens: int
    total_tokens_saved: int
    total_spending: Decimal
    cache_hit_ratio: float
    avg_latency_ms: float
    p95_latency_ms: float
    provider_failure_rate: float
    time_series: list[TimeSeriesPoint]


class RequestTraceItem(BaseModel):
    """Request trace summary for Request Explorer."""

    model_config = ConfigDict(from_attributes=True)

    request_id: str
    tenant_id: str
    user_id: str | None
    project_id: str | None
    provider: str
    model: str
    status: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    tokens_saved: int
    estimated_cost: Decimal
    served_from_cache: bool
    cache_type: str
    latency_ms: float
    retry_count: int
    fallback_used: bool
    quality_degraded: bool
    task_category: str | None
    complexity_score: float | None
    created_at: datetime


class RequestTraceDetail(RequestTraceItem):
    """Full request trace including prompts, routing reason, and error details."""

    original_prompt: str
    optimized_prompt: str
    response: str | None
    routing_strategy: str | None
    routing_reason: str | None
    fallback_reason: str | None
    gateway_latency_ms: float
    provider_latency_ms: float
    cache_similarity_score: float | None
    cache_latency_ms: float
    error_message: str | None


class RequestExplorerResponse(BaseModel):
    """Paginated Request Explorer response."""

    items: list[RequestTraceItem]
    page: int
    page_size: int
    total_items: int
    total_pages: int


class ModelAnalyticsItem(BaseModel):
    """Per-model cost, latency, and token metrics."""

    provider: str
    model: str
    request_count: int
    total_tokens: int
    total_cost: Decimal
    avg_latency_ms: float


class ModelAnalyticsResponse(BaseModel):
    """Response for GET /api/v1/analytics/models."""

    models: list[ModelAnalyticsItem]


class ProviderAnalyticsItem(BaseModel):
    """Per-provider reliability, latency, and circuit state metrics."""

    provider: str
    request_count: int
    success_rate: float
    error_rate: float
    avg_latency_ms: float
    fallback_count: int
    circuit_state: str


class ProviderAnalyticsResponse(BaseModel):
    """Response for GET /api/v1/analytics/providers."""

    providers: list[ProviderAnalyticsItem]


@router.get("/metrics")
def prometheus_metrics() -> Response:
    """Expose Prometheus-formatted gateway metrics."""

    payload = get_metrics_registry().render_prometheus()
    return Response(content=payload, media_type="text/plain; version=0.0.4")


@router.get("/api/v1/analytics/overview", response_model=OverviewAnalyticsResponse)
def get_overview_analytics(
    tenant_id: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> OverviewAnalyticsResponse:
    """Return aggregated FinOps overview metrics and daily time series."""

    effective_tenant = auth.tenant_id if (auth.is_authenticated and auth.role != "admin") else tenant_id
    query = db.query(GatewayRequest)
    if effective_tenant:
        query = query.filter(GatewayRequest.tenant_id == effective_tenant)
    rows = query.order_by(GatewayRequest.created_at.asc()).all()

    total_requests = len(rows)
    if total_requests == 0:
        return OverviewAnalyticsResponse(
            total_requests=0,
            total_tokens=0,
            total_tokens_saved=0,
            total_spending=Decimal("0.000000"),
            cache_hit_ratio=0.0,
            avg_latency_ms=0.0,
            p95_latency_ms=0.0,
            provider_failure_rate=0.0,
            time_series=[],
        )

    total_tokens = sum(r.total_tokens for r in rows)
    total_tokens_saved = sum(r.tokens_saved for r in rows)
    total_spending = sum((Decimal(str(r.estimated_cost)) for r in rows), Decimal("0.000000"))
    cache_hits = sum(1 for r in rows if r.served_from_cache)
    failures = sum(1 for r in rows if r.status != "success")

    latencies = sorted(r.latency_ms for r in rows)
    avg_latency = sum(latencies) / total_requests
    p95_idx = min(int(0.95 * (total_requests - 1)), total_requests - 1)
    p95_latency = latencies[p95_idx]

    buckets: dict[str, dict[str, object]] = defaultdict(
        lambda: {"requests": 0, "tokens": 0, "cost": Decimal("0.000000")}
    )
    for r in rows:
        day = r.created_at.strftime("%Y-%m-%d")
        buckets[day]["requests"] = int(buckets[day]["requests"]) + 1  # type: ignore[arg-type]
        buckets[day]["tokens"] = int(buckets[day]["tokens"]) + r.total_tokens  # type: ignore[arg-type]
        buckets[day]["cost"] = buckets[day]["cost"] + Decimal(str(r.estimated_cost))  # type: ignore[operator]

    time_series = [
        TimeSeriesPoint(
            date=day,
            requests=int(vals["requests"]),  # type: ignore[arg-type]
            tokens=int(vals["tokens"]),  # type: ignore[arg-type]
            cost=vals["cost"],  # type: ignore[arg-type]
        )
        for day, vals in sorted(buckets.items())
    ]

    return OverviewAnalyticsResponse(
        total_requests=total_requests,
        total_tokens=total_tokens,
        total_tokens_saved=total_tokens_saved,
        total_spending=total_spending,
        cache_hit_ratio=round(cache_hits / total_requests, 4),
        avg_latency_ms=round(avg_latency, 2),
        p95_latency_ms=round(p95_latency, 2),
        provider_failure_rate=round(failures / total_requests, 4),
        time_series=time_series,
    )


@router.get("/api/v1/analytics/requests", response_model=RequestExplorerResponse)
def list_request_traces(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    provider: str | None = Query(default=None),
    model: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    tenant_id: str | None = Query(default=None),
    cache_type: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> RequestExplorerResponse:
    """Paginated, filterable Request Explorer over gateway_requests."""

    effective_tenant = auth.tenant_id if (auth.is_authenticated and auth.role != "admin") else tenant_id
    query = db.query(GatewayRequest)
    if provider:
        query = query.filter(GatewayRequest.provider == provider)
    if model:
        query = query.filter(GatewayRequest.model == model)
    if status_filter:
        query = query.filter(GatewayRequest.status == status_filter)
    if effective_tenant:
        query = query.filter(GatewayRequest.tenant_id == effective_tenant)
    if cache_type:
        query = query.filter(GatewayRequest.cache_type == cache_type)

    total_items = query.count()
    offset = (page - 1) * page_size
    rows = (
        query.order_by(GatewayRequest.created_at.desc(), GatewayRequest.id.desc())
        .offset(offset)
        .limit(page_size)
        .all()
    )
    total_pages = (total_items + page_size - 1) // page_size if total_items else 0

    return RequestExplorerResponse(
        items=[RequestTraceItem.model_validate(r) for r in rows],
        page=page,
        page_size=page_size,
        total_items=total_items,
        total_pages=total_pages,
    )


@router.get("/api/v1/analytics/requests/{request_id}", response_model=RequestTraceDetail)
def get_request_trace_detail(
    request_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> RequestTraceDetail:
    """Return full trace details for a single request_id."""

    row = get_gateway_request_by_request_id(db, request_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request trace not found.")
    if auth.is_authenticated and auth.role != "admin" and row.tenant_id != auth.tenant_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant access denied.")
    return RequestTraceDetail.model_validate(row)


@router.get("/api/v1/analytics/models", response_model=ModelAnalyticsResponse)
def get_model_analytics(db: Session = Depends(get_db)) -> ModelAnalyticsResponse:
    """Aggregate cost, latency, and token usage per model."""

    rows = db.query(GatewayRequest).all()
    grouped: dict[tuple[str, str], list[GatewayRequest]] = defaultdict(list)
    for r in rows:
        grouped[(r.provider, r.model)].append(r)

    items = [
        ModelAnalyticsItem(
            provider=prov,
            model=mod,
            request_count=len(group),
            total_tokens=sum(x.total_tokens for x in group),
            total_cost=sum((Decimal(str(x.estimated_cost)) for x in group), Decimal("0.000000")),
            avg_latency_ms=round(sum(x.latency_ms for x in group) / len(group), 2),
        )
        for (prov, mod), group in sorted(grouped.items())
    ]
    return ModelAnalyticsResponse(models=items)


@router.get("/api/v1/analytics/providers", response_model=ProviderAnalyticsResponse)
def get_provider_analytics(
    db: Session = Depends(get_db),
    circuit_breakers: CircuitBreakerRegistry = Depends(get_circuit_breaker_registry),
) -> ProviderAnalyticsResponse:
    """Aggregate reliability, latency, fallback frequency, and circuit state per provider."""

    rows = db.query(GatewayRequest).all()
    snapshots = circuit_breakers.snapshots()
    grouped: dict[str, list[GatewayRequest]] = defaultdict(list)
    for r in rows:
        grouped[r.provider].append(r)

    items: list[ProviderAnalyticsItem] = []
    for prov, group in sorted(grouped.items()):
        total = len(group)
        successes = sum(1 for x in group if x.status == "success")
        errors = total - successes
        fallbacks = sum(1 for x in group if x.fallback_used)
        state = snapshots[prov].state.value if prov in snapshots else "CLOSED"
        items.append(
            ProviderAnalyticsItem(
                provider=prov,
                request_count=total,
                success_rate=round(successes / total, 4),
                error_rate=round(errors / total, 4),
                avg_latency_ms=round(sum(x.latency_ms for x in group) / total, 2),
                fallback_count=fallbacks,
                circuit_state=state,
            )
        )
    return ProviderAnalyticsResponse(providers=items)
