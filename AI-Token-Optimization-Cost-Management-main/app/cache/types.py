"""Shared data structures for exact and semantic caching."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

CacheType = Literal["exact", "semantic", "none"]


@dataclass(slots=True, frozen=True)
class CacheContext:
    """Isolation and eligibility context for cache lookups and stores."""

    tenant_id: str = "default"
    user_id: str | None = None
    provider: str = "gemini"
    model: str = "gemini-flash-lite-latest"
    system_prompt_version: str = "v1"
    temperature: float | None = None
    max_tokens: int | None = None
    is_personalized: bool = False
    is_sensitive: bool = False
    has_multi_turn_context: bool = False

    def scope_key(self) -> str:
        """Return a tenant- and parameter-isolated scope identifier."""

        user_part = self.user_id if (self.is_personalized and self.user_id) else "*"
        return (
            f"{self.tenant_id}:{user_part}:{self.provider}:{self.model}:"
            f"{self.system_prompt_version}"
        )


@dataclass(slots=True)
class CacheLookupResult:
    """Result returned by CacheManager.lookup()."""

    hit: bool
    cache_type: CacheType = "none"
    response: str | None = None
    similarity_score: float | None = None
    cache_key: str | None = None
    latency_ms: float = 0.0
    bypass_reason: str | None = None


@dataclass(slots=True)
class CacheStats:
    """Runtime statistics for exact and semantic caches."""

    exact_hits: int = 0
    exact_misses: int = 0
    semantic_hits: int = 0
    semantic_misses: int = 0
    invalidations: int = 0
    exact_entries: int = 0
    semantic_entries: int = 0
    extra: dict[str, int | float] = field(default_factory=dict)
