"""Multi-tenant API key authentication, hashing, and sliding-window rate limiting."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import secrets
import threading
import time

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.db.database import get_db
from app.models.tenant import APIKey


@dataclass(slots=True, frozen=True)
class AuthContext:
    """Authenticated caller identity and tenant scope."""

    tenant_id: str
    user_id: str | None = None
    role: str = "admin"
    key_id: int | None = None
    is_authenticated: bool = False


def hash_api_key(raw_key: str) -> str:
    """Return the SHA-256 hex digest of an API key."""

    return sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Generate (raw_key, key_prefix, key_hash) for secure storage."""

    raw_key = f"tw_{secrets.token_urlsafe(32)}"
    return raw_key, raw_key[:10], hash_api_key(raw_key)


class SlidingWindowRateLimiter:
    """Thread-safe 60-second sliding-window rate limiter keyed by API key ID."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._windows: dict[int, deque[float]] = defaultdict(deque)

    def check_and_record(self, key_id: int, limit_rpm: int) -> bool:
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            q = self._windows[key_id]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit_rpm:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._windows.clear()


_RATE_LIMITER = SlidingWindowRateLimiter()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    return _RATE_LIMITER


def get_auth_context(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
    limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
) -> AuthContext:
    """Resolve AuthContext from X-API-Key or Bearer token, enforcing rate limits."""

    raw_key = x_api_key
    if not raw_key and authorization and authorization.lower().startswith("bearer "):
        raw_key = authorization[7:].strip()

    settings = get_settings()
    if not raw_key:
        if settings.auth_required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="API key required.",
            )
        return AuthContext(tenant_id="default", role="admin", is_authenticated=False)

    digest = hash_api_key(raw_key.strip())
    record = db.query(APIKey).filter(APIKey.key_hash == digest).first()
    if record is None or not record.is_active or record.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key.",
        )

    if not limiter.check_and_record(record.id, record.rate_limit_rpm):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"API key rate limit exceeded ({record.rate_limit_rpm} req/min).",
        )

    return AuthContext(
        tenant_id=record.tenant_id,
        user_id=record.user_id,
        role=record.role,
        key_id=record.id,
        is_authenticated=True,
    )
