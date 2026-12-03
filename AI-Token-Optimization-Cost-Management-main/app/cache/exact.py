"""Tenant- and parameter-isolated exact-match cache with Redis and in-memory fallback."""

from __future__ import annotations

from hashlib import sha256
import time

from redis import Redis
from redis.exceptions import RedisError

from app.cache.types import CacheContext


class ExactCache:
    """Deterministic SHA-256 exact-match cache supporting Redis and in-memory fallback."""

    def __init__(
        self,
        *,
        redis_client: Redis | None = None,
        ttl_seconds: int = 3600,
        in_memory_fallback: bool = True,
    ) -> None:
        self._redis = redis_client
        self._ttl_seconds = ttl_seconds
        self._in_memory_fallback = in_memory_fallback
        self._memory: dict[str, tuple[str, float]] = {}
        self.hits = 0
        self.misses = 0
        self.invalidations = 0

    def build_key(self, prompt: str, context: CacheContext) -> str:
        """Build a deterministic SHA-256 key isolated by tenant, user (if personalized), and params."""

        normalized_prompt = " ".join(prompt.strip().split())
        user_scope = context.user_id if (context.is_personalized and context.user_id) else "*"
        identity_payload = (
            f"{context.tenant_id}|{user_scope}|{context.provider}|{context.model}|"
            f"{context.system_prompt_version}|{context.temperature}|{context.max_tokens}|"
            f"{normalized_prompt}"
        )
        digest = sha256(identity_payload.encode("utf-8")).hexdigest()
        return f"tokenwise:exact:{context.tenant_id}:{context.model}:{digest}"

    def get(self, prompt: str, context: CacheContext) -> tuple[str | None, str]:
        """Look up an exact cached response. Returns (response_or_none, cache_key)."""

        key = self.build_key(prompt, context)

        if self._redis is not None:
            try:
                value = self._redis.get(key)
                if value is not None:
                    self.hits += 1
                    return str(value), key
                self.misses += 1
                return None, key
            except RedisError:
                if not self._in_memory_fallback:
                    self.misses += 1
                    return None, key

        if self._in_memory_fallback:
            entry = self._memory.get(key)
            if entry is not None:
                value, expires_at = entry
                if time.monotonic() < expires_at:
                    self.hits += 1
                    return value, key
                del self._memory[key]

        self.misses += 1
        return None, key

    def set(self, prompt: str, response: str, context: CacheContext) -> str:
        """Store a response in the exact cache and return the cache key."""

        key = self.build_key(prompt, context)

        if self._redis is not None:
            try:
                self._redis.setex(key, self._ttl_seconds, response)
                return key
            except RedisError:
                if not self._in_memory_fallback:
                    return key

        if self._in_memory_fallback:
            self._memory[key] = (response, time.monotonic() + self._ttl_seconds)

        return key

    def invalidate_tenant(self, tenant_id: str | None = None) -> int:
        """Invalidate exact cache entries for a tenant (or all if tenant_id is None)."""

        removed = 0
        if self._redis is not None:
            try:
                pattern = f"tokenwise:exact:{tenant_id}:*" if tenant_id else "tokenwise:exact:*"
                keys = list(self._redis.scan_iter(match=pattern))
                if keys:
                    removed += int(self._redis.delete(*keys))
            except RedisError:
                pass

        if tenant_id is None:
            removed += len(self._memory)
            self._memory.clear()
        else:
            prefix = f"tokenwise:exact:{tenant_id}:"
            to_delete = [k for k in self._memory if k.startswith(prefix)]
            for k in to_delete:
                del self._memory[k]
            removed += len(to_delete)

        self.invalidations += removed
        return removed

    def entry_count(self) -> int:
        """Return approximate number of active exact cache entries."""

        now = time.monotonic()
        expired = [k for k, (_, exp) in self._memory.items() if exp <= now]
        for k in expired:
            del self._memory[k]
        return len(self._memory)
