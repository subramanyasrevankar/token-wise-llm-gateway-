"""Unit and integration tests for Phase 4 exact and semantic caching."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.cache.exact import ExactCache
from app.cache.manager import CacheManager
from app.cache.semantic import SemanticCache
from app.cache.types import CacheContext
from tests.conftest import FakeProvider


def test_exact_cache_isolates_by_tenant_and_parameters() -> None:
    exact = ExactCache(in_memory_fallback=True)
    ctx_a = CacheContext(tenant_id="tenant-a", model="gemini-flash-lite-latest", temperature=0.2)
    ctx_b = CacheContext(tenant_id="tenant-b", model="gemini-flash-lite-latest", temperature=0.2)
    ctx_a_temp = CacheContext(tenant_id="tenant-a", model="gemini-flash-lite-latest", temperature=0.9)

    exact.set("Explain Redis", "Redis is an in-memory store.", ctx_a)

    hit_a, _ = exact.get("  Explain   Redis ", ctx_a)
    assert hit_a == "Redis is an in-memory store."

    hit_b, _ = exact.get("Explain Redis", ctx_b)
    assert hit_b is None

    hit_temp, _ = exact.get("Explain Redis", ctx_a_temp)
    assert hit_temp is None


def test_semantic_cache_matches_paraphrase_and_blocks_unsafe_contexts() -> None:
    semantic = SemanticCache(in_memory_fallback=True, similarity_threshold=0.70)
    ctx_public = CacheContext(tenant_id="acme", model="gemini-flash-lite-latest")

    assert semantic.set("What is the capital of France?", "Paris.", ctx_public) is True

    # Paraphrase within same tenant hits semantic cache
    hit_text, score, bypass = semantic.get("Tell me the capital city of France.", ctx_public)
    assert hit_text == "Paris."
    assert score is not None and score >= 0.70
    assert bypass is None

    # Cross-tenant isolation: different tenant must miss
    ctx_other = CacheContext(tenant_id="other-corp", model="gemini-flash-lite-latest")
    other_hit, _, _ = semantic.get("Tell me the capital city of France.", ctx_other)
    assert other_hit is None

    # Safety guards: personalized / sensitive / multi-turn / high temperature bypass semantic cache
    for unsafe_ctx, expected_reason in [
        (CacheContext(tenant_id="acme", is_personalized=True, user_id="u1"), "personalized_context"),
        (CacheContext(tenant_id="acme", is_sensitive=True), "sensitive_context"),
        (CacheContext(tenant_id="acme", has_multi_turn_context=True), "multi_turn_context"),
        (CacheContext(tenant_id="acme", temperature=0.95), "high_temperature"),
    ]:
        res, _, reason = semantic.get("Tell me the capital city of France.", unsafe_ctx)
        assert res is None
        assert reason == expected_reason


def test_gateway_semantic_cache_analytics_and_invalidation_endpoints(
    client: TestClient,
    fake_provider: FakeProvider,
) -> None:
    # 1. First request misses both exact & semantic caches
    r1 = client.post(
        "/api/v1/gateway/chat",
        json={"prompt": "What is the capital of France?", "tenant_id": "t1"},
    )
    assert r1.status_code == 200
    assert r1.json()["cache"]["hit"] is False
    assert r1.json()["cache"]["cache_type"] == "none"
    assert len(fake_provider.calls) == 1

    # 2. Exact repeat hits exact cache
    r2 = client.post(
        "/api/v1/gateway/chat",
        json={"prompt": "What is the capital of France?", "tenant_id": "t1"},
    )
    assert r2.status_code == 200
    assert r2.json()["cache"]["hit"] is True
    assert r2.json()["cache"]["cache_type"] == "exact"
    assert len(fake_provider.calls) == 1

    # 3. Paraphrase hits semantic cache
    r3 = client.post(
        "/api/v1/gateway/chat",
        json={"prompt": "Tell me the capital city of France.", "tenant_id": "t1"},
    )
    assert r3.status_code == 200
    assert r3.json()["cache"]["hit"] is True
    assert r3.json()["cache"]["cache_type"] == "semantic"
    assert r3.json()["cache"]["similarity_score"] >= 0.70
    assert len(fake_provider.calls) == 1

    # 4. Analytics endpoint reports exact and semantic metrics
    analytics = client.get("/api/v1/analytics/cache")
    assert analytics.status_code == 200
    stats = analytics.json()
    assert stats["exact_hits"] == 1
    assert stats["semantic_hits"] == 1
    assert stats["total_requests"] == 3
    assert stats["exact_entries"] >= 1
    assert stats["semantic_entries"] >= 1

    # 5. Invalidate tenant t1 clears entries
    inv = client.post("/api/v1/cache/invalidate", json={"tenant_id": "t1"})
    assert inv.status_code == 200
    assert inv.json()["total_removed"] >= 2

    # 6. Subsequent request misses cache and calls provider again
    r4 = client.post(
        "/api/v1/gateway/chat",
        json={"prompt": "What is the capital of France?", "tenant_id": "t1"},
    )
    assert r4.status_code == 200
    assert r4.json()["cache"]["hit"] is False
    assert len(fake_provider.calls) == 2
