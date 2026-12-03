"""Embedding providers and vector similarity utilities for semantic caching."""

from __future__ import annotations

from hashlib import sha256
import math
import re
from typing import Protocol


class EmbeddingProvider(Protocol):
    """Protocol for text embedding providers used by SemanticCache."""

    provider_name: str

    def embed(self, text: str) -> list[float]:
        ...


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""

    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0

    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(min(dot / (norm_a * norm_b), 1.0), -1.0)


_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "of",
        "in",
        "on",
        "at",
        "to",
        "for",
        "me",
        "tell",
        "what",
        "which",
        "please",
        "can",
        "could",
        "you",
    }
)


class LocalHashingEmbeddingProvider:
    """Deterministic L2-normalized feature-hashing embedder with zero external dependencies."""

    provider_name = "local_hashing"

    def __init__(self, dimensions: int = 128) -> None:
        self._dimensions = dimensions

    def embed(self, text: str) -> list[float]:
        tokens = [
            tok
            for tok in re.findall(r"[a-z0-9]+", text.lower())
            if tok and tok not in _STOPWORDS
        ]
        if not tokens:
            tokens = re.findall(r"[a-z0-9]+", text.lower())

        vec = [0.0] * self._dimensions
        if not tokens:
            return vec

        # Add unigram + character trigram features for robust paraphrase matching
        features: list[tuple[str, float]] = []
        for tok in tokens:
            features.append((f"w:{tok}", 3.0))
            if len(tok) >= 3:
                for i in range(len(tok) - 2):
                    features.append((f"c:{tok[i:i+3]}", 0.25))

        for i in range(len(tokens) - 1):
            features.append((f"b:{tokens[i]}_{tokens[i+1]}", 0.75))

        for feat, weight in features:
            digest = sha256(feat.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % self._dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * weight

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0.0:
            vec = [v / norm for v in vec]
        return vec
