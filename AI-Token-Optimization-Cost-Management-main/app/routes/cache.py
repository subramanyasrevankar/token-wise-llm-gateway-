"""FastAPI routes for cache analytics and invalidation."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.cache.manager import CacheManager
from app.db.database import get_db
from app.models.gateway_request import GatewayRequest
from app.routes.gateway import get_cache_manager

router = APIRouter(prefix="/api/v1", tags=["Cache Analytics"])


class CacheAnalyticsResponse(BaseModel):
    """Aggregated exact and semantic cache analytics."""

    exact_hits: int
    exact_misses: int
    exact_hit_ratio: float
    semantic_hits: int
    semantic_misses: int
    semantic_hit_ratio: float
    total_cache_hits: int
    total_requests: int
    overall_hit_ratio: float
    average_cache_latency_ms: float
    exact_entries: int
    semantic_entries: int
    invalidations: int


class CacheInvalidateRequest(BaseModel):
    """Request payload for cache invalidation."""

    tenant_id: str | None = None


class CacheInvalidateResponse(BaseModel):
    """Response payload for cache invalidation."""

    exact_removed: int
    semantic_removed: int
    total_removed: int


@router.get("/analytics/cache", response_model=CacheAnalyticsResponse)
def get_cache_analytics(
    db: Session = Depends(get_db),
    cache_manager: CacheManager = Depends(get_cache_manager),
) -> CacheAnalyticsResponse:
    """Return exact and semantic cache hit/miss ratios, latency, and entry counts."""

    stats = cache_manager.get_stats()

    total_requests, avg_cache_latency = (
        db.query(
            func.count(GatewayRequest.id),
            func.coalesce(func.avg(GatewayRequest.cache_latency_ms), 0.0),
        ).one()
    )

    exact_total = stats.exact_hits + stats.exact_misses
    semantic_total = stats.semantic_hits + stats.semantic_misses
    total_hits = stats.exact_hits + stats.semantic_hits
    total_lookups = max(exact_total, int(total_requests))

    return CacheAnalyticsResponse(
        exact_hits=stats.exact_hits,
        exact_misses=stats.exact_misses,
        exact_hit_ratio=round(stats.exact_hits / exact_total, 4) if exact_total else 0.0,
        semantic_hits=stats.semantic_hits,
        semantic_misses=stats.semantic_misses,
        semantic_hit_ratio=round(stats.semantic_hits / semantic_total, 4) if semantic_total else 0.0,
        total_cache_hits=total_hits,
        total_requests=int(total_requests),
        overall_hit_ratio=round(total_hits / total_lookups, 4) if total_lookups else 0.0,
        average_cache_latency_ms=round(float(avg_cache_latency), 3),
        exact_entries=stats.exact_entries,
        semantic_entries=stats.semantic_entries,
        invalidations=stats.invalidations,
    )


@router.post("/cache/invalidate", response_model=CacheInvalidateResponse)
def invalidate_cache(
    payload: CacheInvalidateRequest,
    cache_manager: CacheManager = Depends(get_cache_manager),
) -> CacheInvalidateResponse:
    """Invalidate exact and semantic cache entries for a tenant or globally."""

    result = cache_manager.invalidate(tenant_id=payload.tenant_id)
    return CacheInvalidateResponse(**result)
