"""Advanced caching package (exact-match and semantic vector caching)."""

from app.cache.embeddings import (
    EmbeddingProvider,
    LocalHashingEmbeddingProvider,
    cosine_similarity,
)
from app.cache.exact import ExactCache
from app.cache.manager import CacheManager
from app.cache.semantic import SemanticCache
from app.cache.types import CacheContext, CacheLookupResult, CacheStats, CacheType

__all__ = [
    "CacheContext",
    "CacheLookupResult",
    "CacheManager",
    "CacheStats",
    "CacheType",
    "EmbeddingProvider",
    "ExactCache",
    "LocalHashingEmbeddingProvider",
    "SemanticCache",
    "cosine_similarity",
]
