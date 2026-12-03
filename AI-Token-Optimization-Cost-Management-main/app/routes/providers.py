"""FastAPI routes for provider health and status."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.providers.registry import ProviderRegistry
from app.reliability.circuit_breaker import CircuitBreakerRegistry
from app.routes.gateway import get_circuit_breaker_registry, get_provider_registry

router = APIRouter(prefix="/api/v1/providers", tags=["Providers"])


class ProviderHealthItem(BaseModel):
    """Health status for a single LLM provider."""

    provider: str
    configured: bool
    healthy: bool
    detail: str
    latency_ms: float | None = None
    circuit_state: str = "CLOSED"
    failure_count: int = 0


class ProviderHealthListResponse(BaseModel):
    """Aggregated health status across all registered LLM providers."""

    status: str
    default_provider: str
    providers: list[ProviderHealthItem]


@router.get("/health", response_model=ProviderHealthListResponse)
def get_providers_health(
    registry: ProviderRegistry = Depends(get_provider_registry),
    circuit_breakers: CircuitBreakerRegistry = Depends(get_circuit_breaker_registry),
) -> ProviderHealthListResponse:
    """Return configuration, circuit breaker state, and health status for all providers."""

    checks = registry.check_all_health()
    snapshots = circuit_breakers.snapshots()
    any_healthy = any(item.configured and item.healthy for item in checks)

    return ProviderHealthListResponse(
        status="ok" if any_healthy else "degraded",
        default_provider=registry.default_provider,
        providers=[
            ProviderHealthItem(
                provider=item.provider,
                configured=item.configured,
                healthy=item.healthy,
                detail=item.detail,
                latency_ms=item.latency_ms,
                circuit_state=snapshots[item.provider].state.value if item.provider in snapshots else "CLOSED",
                failure_count=snapshots[item.provider].failure_count if item.provider in snapshots else 0,
            )
            for item in checks
        ],
    )
