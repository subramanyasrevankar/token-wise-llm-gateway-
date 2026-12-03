"""Shared pytest fixtures for unit and integration tests."""

from __future__ import annotations

from collections.abc import Generator, Iterator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.cache.exact import ExactCache
from app.cache.manager import CacheManager
from app.cache.semantic import SemanticCache
from app.config.settings import Settings
from app.db.base import Base
from app.db.database import get_db
from app.main import app as fastapi_app
from app.providers.base import BaseLLMProvider
from app.providers.registry import ProviderRegistry
from app.providers.types import (
    LLMRequest,
    LLMResponse,
    ModelInfo,
    ProviderHealth,
    TokenUsage,
)
from app.reliability.circuit_breaker import CircuitBreakerRegistry
from app.routes.gateway import get_cache_manager, get_circuit_breaker_registry, get_provider_registry

# Ensure all ORM models are registered on Base.metadata
import app.models.ai_request  # noqa: F401
import app.models.async_task  # noqa: F401
import app.models.budget  # noqa: F401
import app.models.conversation  # noqa: F401
import app.models.evaluation  # noqa: F401
import app.models.gateway_request  # noqa: F401
import app.models.routing_policy  # noqa: F401
import app.models.tenant  # noqa: F401


class FakeProvider(BaseLLMProvider):
    """Deterministic in-memory LLM provider for gateway tests."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        configured: bool = True,
        response_text: str = "Mocked LLM response",
        input_tokens: int = 10,
        output_tokens: int = 20,
        error_to_raise: Exception | None = None,
    ) -> None:
        self._configured = configured
        self._response_text = response_text
        self._input_tokens = input_tokens
        self._output_tokens = output_tokens
        self._error_to_raise = error_to_raise
        self.calls: list[LLMRequest] = []

    def is_configured(self) -> bool:
        return self._configured

    def list_models(self) -> list[ModelInfo]:
        return [
            ModelInfo(
                provider="gemini",
                model_id="gemini-flash-lite-latest",
                display_name="Gemini Flash Lite (Latest)",
                input_cost_per_million=0.075,
                output_cost_per_million=0.30,
                quality_tier="economy",
            ),
            ModelInfo(
                provider="gemini",
                model_id="gemini-2.5-pro",
                display_name="Gemini 2.5 Pro",
                input_cost_per_million=1.25,
                output_cost_per_million=5.00,
                quality_tier="flagship",
            ),
        ]

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        if self._error_to_raise is not None:
            raise self._error_to_raise

        return LLMResponse(
            text=self._response_text,
            provider=self.provider_name,
            model=request.model,
            usage=TokenUsage(
                input_tokens=self._input_tokens,
                output_tokens=self._output_tokens,
                total_tokens=self._input_tokens + self._output_tokens,
                estimated=False,
            ),
            latency_ms=12.5,
        )

    def stream(self, request: LLMRequest) -> Iterator[str]:
        yield self._response_text

    def count_tokens(self, text: str, model: str | None = None) -> int:
        return len(text.split())

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name,
            configured=self._configured,
            healthy=self._configured,
            detail="ok" if self._configured else "not configured",
        )


class InMemoryCacheService:
    """In-memory drop-in replacement for CacheService in tests."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    def get_cached_response(self, prompt: str) -> str | None:
        return self._store.get(prompt)

    def store_response(self, prompt: str, response: str) -> None:
        self._store[prompt] = response

    def is_available(self) -> bool:
        return True


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        gemini_api_key="",
        gemini_model="gemini-flash-lite-latest",
        database_url="sqlite:///:memory:",
        redis_url="",
        input_cost_per_million_tokens=0.075,
        output_cost_per_million_tokens=0.30,
    )


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def fake_provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture()
def client(db_session: Session, fake_provider: FakeProvider) -> Generator[TestClient, None, None]:
    registry = ProviderRegistry(
        default_provider="gemini",
        default_model="gemini-flash-lite-latest",
    )
    registry.register(fake_provider)
    cache_manager = CacheManager(
        exact_cache=ExactCache(in_memory_fallback=True),
        semantic_cache=SemanticCache(in_memory_fallback=True, similarity_threshold=0.70),
    )

    def _override_db() -> Generator[Session, None, None]:
        yield db_session

    fastapi_app.dependency_overrides[get_db] = _override_db
    fastapi_app.dependency_overrides[get_provider_registry] = lambda: registry
    fastapi_app.dependency_overrides[get_cache_manager] = lambda: cache_manager
    fastapi_app.dependency_overrides[get_circuit_breaker_registry] = lambda: CircuitBreakerRegistry()

    with TestClient(fastapi_app) as test_client:
        yield test_client

    fastapi_app.dependency_overrides.clear()
