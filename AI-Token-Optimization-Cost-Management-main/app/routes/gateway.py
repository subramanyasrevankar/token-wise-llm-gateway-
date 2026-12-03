"""FastAPI routes for the unified /api/v1/gateway endpoints."""

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.security import AuthContext, get_auth_context
from app.budgets.engine import BudgetApprovalRequiredError, BudgetExceededError
from app.cache.manager import CacheManager
from app.config.settings import get_settings
from app.db.database import get_db
from app.gateway.schemas import (
    GatewayChatRequest,
    GatewayChatResponse,
    GatewayModelItem,
    GatewayModelsResponse,
)
from app.gateway.service import GatewayService
from app.providers.exceptions import (
    ProviderAuthError,
    ProviderConfigError,
    ProviderError,
    ProviderNetworkError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.providers.registry import ProviderRegistry, build_default_registry
from app.reliability.circuit_breaker import CircuitBreakerRegistry

router = APIRouter(prefix="/api/v1/gateway", tags=["Gateway v1"])


def get_provider_registry() -> ProviderRegistry:
    """FastAPI dependency returning the configured ProviderRegistry."""

    return build_default_registry(get_settings())


@lru_cache(maxsize=1)
def get_cache_manager() -> CacheManager:
    """Return a shared CacheManager instance across requests."""

    return CacheManager.from_settings(get_settings())


@lru_cache(maxsize=1)
def get_circuit_breaker_registry() -> CircuitBreakerRegistry:
    """Return a shared CircuitBreakerRegistry across requests."""

    settings = get_settings()
    return CircuitBreakerRegistry(
        failure_threshold=settings.circuit_breaker_failure_threshold,
        recovery_timeout_seconds=settings.circuit_breaker_recovery_seconds,
    )


@router.post("/chat", response_model=GatewayChatResponse)
def gateway_chat(
    payload: GatewayChatRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    registry: ProviderRegistry = Depends(get_provider_registry),
    cache_manager: CacheManager = Depends(get_cache_manager),
    circuit_breakers: CircuitBreakerRegistry = Depends(get_circuit_breaker_registry),
) -> GatewayChatResponse:
    """Execute a standardized LLM gateway chat request."""

    if auth.is_authenticated and auth.role != "admin":
        payload = payload.model_copy(
            update={
                "tenant_id": auth.tenant_id,
                "user_id": auth.user_id or payload.user_id,
            }
        )

    settings = get_settings()
    service = GatewayService(
        settings=settings,
        db=db,
        registry=registry,
        cache_manager=cache_manager,
        circuit_breakers=circuit_breakers,
    )

    try:
        return service.process_chat(payload)
    except BudgetExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=str(exc),
        ) from exc
    except BudgetApprovalRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except ProviderAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except ProviderConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except ProviderRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except ProviderTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=str(exc),
        ) from exc
    except (ProviderNetworkError, ProviderUnavailableError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except ProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get("/models", response_model=GatewayModelsResponse)
def list_gateway_models(
    registry: ProviderRegistry = Depends(get_provider_registry),
) -> GatewayModelsResponse:
    """List all models registered in the gateway and their configuration status."""

    items: list[GatewayModelItem] = []
    for provider in registry.list_providers():
        configured = provider.is_configured()
        for model in provider.list_models():
            items.append(
                GatewayModelItem(
                    provider=model.provider,
                    model_id=model.model_id,
                    display_name=model.display_name,
                    input_cost_per_million=model.input_cost_per_million,
                    output_cost_per_million=model.output_cost_per_million,
                    context_window=model.context_window,
                    supports_streaming=model.supports_streaming,
                    quality_tier=model.quality_tier,
                    configured=configured,
                )
            )

    return GatewayModelsResponse(
        models=items,
        default_provider=registry.default_provider,
        default_model=registry.default_model,
    )
