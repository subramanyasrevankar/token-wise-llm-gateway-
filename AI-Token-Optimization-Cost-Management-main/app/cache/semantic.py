"""Tenant-isolated semantic cache using embeddings and cosine similarity."""

from __future__ import annotations

from dataclasses import dataclass
import json
import time

from redis import Redis
from redis.exceptions import RedisError

from app.cache.embeddings import (
    EmbeddingProvider,
    LocalHashingEmbeddingProvider,
    cosine_similarity,
)
from app.cache.types import CacheContext


@dataclass(slots=True)
class _SemanticEntry:
    prompt: str
    response: str
    embedding: list[float]
    expires_at: float


class SemanticCache:
    """Embedding-based semantic cache with strict tenant/context isolation."""

    def __init__(
        self,
        *,
        redis_client: Redis | None = None,
        embedder: EmbeddingProvider | None = None,
        similarity_threshold: float = 0.85,
        ttl_seconds: int = 3600,
        in_memory_fallback: bool = True,
    ) -> None:
        self._redis = redis_client
        self._embedder = embedder or LocalHashingEmbeddingProvider()
        self._threshold = similarity_threshold
        self._ttl_seconds = ttl_seconds
        self._in_memory_fallback = in_memory_fallback
        self._memory: dict[str, list[_SemanticEntry]] = {}
        self.hits = 0
        self.misses = 0
        self.invalidations = 0

    def is_eligible(self, context: CacheContext) -> tuple[bool, str | None]:
        """Determine whether semantic cache reuse is safe for this request context."""

        if context.is_sensitive:
            return False, "sensitive_context"
        if context.is_personalized:
            return False, "personalized_context"
        if context.has_multi_turn_context:
            return False, "multi_turn_context"
        if context.temperature is not None and context.temperature > 0.7:
            return False, "high_temperature"
        return True, None

    def get(
        self,
        prompt: str,
        context: CacheContext,
        *,
        threshold: float | None = None,
    ) -> tuple[str | None, float | None, str | None]:
        """Search for a semantically similar cached response within the isolated scope."""

        eligible, reason = self.is_eligible(context)
        if not eligible:
            return None, None, reason

        query_vec = self._embedder.embed(prompt)
        min_score = threshold if threshold is not None else self._threshold
        scope = context.scope_key()
        entries = self._load_scope_entries(scope)

        best_entry: _SemanticEntry | None = None
        best_score = -1.0
        now = time.time()

        for entry in entries:
            if entry.expires_at <= now:
                continue
            score = cosine_similarity(query_vec, entry.embedding)
            if score > best_score:
                best_score = score
                best_entry = entry

        if best_entry is not None and best_score >= min_score:
            self.hits += 1
            return best_entry.response, round(best_score, 4), None

        self.misses += 1
        return None, (round(best_score, 4) if best_entry is not None else None), None

    def set(self, prompt: str, response: str, context: CacheContext) -> bool:
        """Store a prompt/response embedding in the isolated semantic cache scope."""

        eligible, _ = self.is_eligible(context)
        if not eligible:
            return False

        embedding = self._embedder.embed(prompt)
        scope = context.scope_key()
        expires_at = time.time() + self._ttl_seconds
        entry = _SemanticEntry(
            prompt=prompt,
            response=response,
            embedding=embedding,
            expires_at=expires_at,
        )

        if self._redis is not None:
            try:
                redis_key = f"tokenwise:semantic:{scope}"
                payload = json.dumps(
                    {
                        "prompt": prompt,
                        "response": response,
                        "embedding": embedding,
                        "expires_at": expires_at,
                    }
                )
                self._redis.rpush(redis_key, payload)
                self._redis.expire(redis_key, self._ttl_seconds)
                return True
            except RedisError:
                if not self._in_memory_fallback:
                    return False

        if self._in_memory_fallback:
            bucket = self._memory.setdefault(scope, [])
            bucket.append(entry)
            return True

        return False

    def invalidate_tenant(self, tenant_id: str | None = None) -> int:
        """Invalidate semantic cache entries for a tenant (or all if tenant_id is None)."""

        removed = 0
        if self._redis is not None:
            try:
                pattern = (
                    f"tokenwise:semantic:{tenant_id}:*"
                    if tenant_id
                    else "tokenwise:semantic:*"
                )
                keys = list(self._redis.scan_iter(match=pattern))
                if keys:
                    removed += int(self._redis.delete(*keys))
            except RedisError:
                pass

        if tenant_id is None:
            removed += sum(len(v) for v in self._memory.values())
            self._memory.clear()
        else:
            prefix = f"{tenant_id}:"
            to_delete = [s for s in self._memory if s.startswith(prefix)]
            for s in to_delete:
                removed += len(self._memory[s])
                del self._memory[s]

        self.invalidations += removed
        return removed

    def entry_count(self) -> int:
        """Return number of active in-memory semantic entries."""

        now = time.time()
        total = 0
        for scope, entries in list(self._memory.items()):
            active = [e for e in entries if e.expires_at > now]
            if active:
                self._memory[scope] = active
                total += len(active)
            else:
                del self._memory[scope]
        return total

    def _load_scope_entries(self, scope: str) -> list[_SemanticEntry]:
        if self._redis is not None:
            try:
                raw_items = self._redis.lrange(f"tokenwise:semantic:{scope}", 0, -1)
                parsed: list[_SemanticEntry] = []
                for item in raw_items:
                    data = json.loads(item)
                    parsed.append(
                        _SemanticEntry(
                            prompt=data["prompt"],
                            response=data["response"],
                            embedding=data["embedding"],
                            expires_at=float(data["expires_at"]),
                        )
                    )
                return parsed
            except (RedisError, ValueError, KeyError):
                if not self._in_memory_fallback:
                    return []

        return self._memory.get(scope, [])
