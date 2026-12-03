"""Retry policy with exponential backoff, jitter, and Retry-After support."""

from __future__ import annotations

from dataclasses import dataclass
import random
import time
from typing import Callable

from app.providers.exceptions import ProviderError, ProviderRateLimitError


@dataclass(slots=True, frozen=True)
class RetryPolicy:
    """Configurable retry and backoff policy for retryable provider errors."""

    max_retries: int = 2
    base_delay_seconds: float = 0.2
    max_delay_seconds: float = 5.0
    jitter_factor: float = 0.2

    def is_retryable(self, exc: Exception) -> bool:
        """Return True only for transient/retryable provider errors."""

        return isinstance(exc, ProviderError) and bool(exc.retryable)

    def compute_delay(self, attempt: int, exc: Exception | None = None) -> float:
        """Compute backoff delay in seconds, honoring Retry-After when present."""

        if isinstance(exc, ProviderRateLimitError) and exc.retry_after_seconds is not None:
            return min(max(exc.retry_after_seconds, 0.0), self.max_delay_seconds)

        exp = min(self.base_delay_seconds * (2 ** max(attempt, 0)), self.max_delay_seconds)
        jitter = exp * self.jitter_factor * random.uniform(-1.0, 1.0)
        return round(max(0.0, min(exp + jitter, self.max_delay_seconds)), 4)


def sleep_with_policy(
    policy: RetryPolicy,
    attempt: int,
    exc: Exception | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> float:
    """Sleep for the computed backoff delay and return the delay used."""

    delay = policy.compute_delay(attempt, exc)
    if delay > 0:
        sleep_fn(delay)
    return delay
