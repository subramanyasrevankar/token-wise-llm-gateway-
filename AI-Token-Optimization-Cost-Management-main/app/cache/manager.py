"""Unified CacheManager coordinating ExactCache and SemanticCache."""

from __future__ import annotations

import time

from redis import Redis

from app.cache.embeddings import EmbeddingProvider
from app.cache.exact import ExactCache
from app.cache.semantic import SemanticCache
from app.cache.types import CacheContext, CacheLookupResult, CacheStats
from app.config.settings import Settings


class CacheManager:
    """Coordinates exact and semantic cache lookups, stores, invalidations, and stats."""

    def __init__(
        self,
        *,
        exact_cache: ExactCache | None = None,
        semantic_cache: SemanticCache | None = None,
        exact_enabled: bool = True,
        semantic_enabled: bool = True,
    ) -> None:
        self.exact = exact_cache or ExactCache()
        self.semantic = semantic_cache or SemanticCache()
        self.exact_enabled = exact_enabled
        self.semantic_enabled = semantic_enabled

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        embedder: EmbeddingProvider | None = None,
    ) -> "CacheManager":
        redis_client: Redis | None = None
        if settings.redis_url.strip():
            redis_client = Redis.from_url(settings.redis_url, decode_responses=True)

        exact_cache = ExactCache(
            redis_client=redis_client,
            ttl_seconds=settings.cache_ttl_seconds,
            in_memory_fallback=settings.cache_in_memory_fallback,
        )
        semantic_cache = SemanticCache(
            redis_client=redis_client,
            embedder=embedder,
            similarity_threshold=settings.semantic_cache_threshold,
            ttl_seconds=settings.semantic_cache_ttl_seconds,
            in_memory_fallback=settings.cache_in_memory_fallback,
        )
        return cls(
            exact_cache=exact_cache,
            semantic_cache=semantic_cache,
            exact_enabled=settings.exact_cache_enabled,
            semantic_enabled=settings.semantic_cache_enabled,
        )

    def lookup(
        self,
        prompt: str,
        context: CacheContext,
        *,
        use_exact: bool = True,
        use_semantic: bool = True,
    ) -> CacheLookupResult:
        """Check exact cache first, then semantic cache if eligible."""

        start = time.perf_counter()

        if self.exact_enabled and use_exact:
            exact_hit, cache_key = self.exact.get(prompt, context)
            if exact_hit is not None:
                return CacheLookupResult(
                    hit=True,
                    cache_type="exact",
                    response=exact_hit,
                    similarity_score=1.0,
                    cache_key=cache_key,
                    latency_ms=round((time.perf_counter() - start) * 1000.0, 3),
                )

        bypass_reason: str | None = None
        if self.semantic_enabled and use_semantic:
            sem_hit, similarity, bypass_reason = self.semantic.get(prompt, context)
            if sem_hit is not None:
                return CacheLookupResult(
                    hit=True,
                    cache_type="semantic",
                    response=sem_hit,
                    similarity_score=similarity,
                    latency_ms=round((time.perf_counter() - start) * 1000.0, 3),
                )

        return CacheLookupResult(
            hit=False,
            cache_type="none",
            response=None,
            similarity_score=None,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 3),
            bypass_reason=bypass_reason,
        )

    def store(
        self,
        prompt: str,
        response: str,
        context: CacheContext,
        *,
        use_exact: bool = True,
        use_semantic: bool = True,
    ) -> None:
        """Store response in enabled caches."""

        if self.exact_enabled and use_exact:
            self.exact.set(prompt, response, context)
        if self.semantic_enabled and use_semantic:
            self.semantic.set(prompt, response, context)

    def invalidate(self, tenant_id: str | None = None) -> dict[str, int]:
        """Invalidate exact and semantic caches for a tenant or globally."""

        exact_removed = self.exact.invalidate_tenant(tenant_id)
        semantic_removed = self.semantic.invalidate_tenant(tenant_id)
        return {
            "exact_removed": exact_removed,
            "semantic_removed": semantic_removed,
            "total_removed": exact_removed + semantic_removed,
        }

    def get_stats(self) -> CacheStats:
        """Return aggregated runtime statistics."""

        return CacheStats(
            exact_hits=self.exact.hits,
            exact_misses=self.exact.misses,
            semantic_hits=self.semantic.hits,
            semantic_misses=self.semantic.misses,
            invalidations=self.exact.invalidations + self.semantic.invalidations,
            exact_entries=self.exact.entry_count(),
            semantic_entries=self.semantic.entry_count(),
        )
