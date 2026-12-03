"""Security and multi-tenant isolation tests for Phase 10 & 11."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth.security import get_rate_limiter, hash_api_key
from app.models.tenant import APIKey


def test_api_keys_are_hashed_and_enforce_tenant_isolation_and_revocation(
    client: TestClient,
    db_session: Session,
) -> None:
    get_rate_limiter().reset()

    # Create tenant & issue developer key for tenant-alpha
    t_res = client.post("/api/v1/auth/tenants", json={"tenant_id": "tenant-alpha", "name": "Alpha"})
    assert t_res.status_code == 201

    p_res = client.post(
        "/api/v1/auth/projects",
        json={"project_id": "proj-alpha", "tenant_id": "tenant-alpha", "name": "Alpha Core"},
    )
    assert p_res.status_code == 201

    key_res = client.post(
        "/api/v1/auth/keys",
        json={
            "tenant_id": "tenant-alpha",
            "user_id": "alice",
            "role": "developer",
            "rate_limit_rpm": 2,
        },
    )
    assert key_res.status_code == 201
    raw_key = key_res.json()["raw_key"]
    key_id = key_res.json()["id"]

    # Verify DB stores SHA-256 hash, never the raw key
    db_key = db_session.get(APIKey, key_id)
    assert db_key is not None
    assert db_key.key_hash == hash_api_key(raw_key)
    assert db_key.key_hash != raw_key

    # Spoofed tenant_id="tenant-beta" in body must be overridden by backend AuthContext!
    r1 = client.post(
        "/api/v1/gateway/chat",
        headers={"X-API-Key": raw_key},
        json={"prompt": "Hello Alpha", "tenant_id": "tenant-beta", "use_cache": False},
    )
    assert r1.status_code == 200
    req_id = r1.json()["request_id"]

    # Verify trace belongs to tenant-alpha, not tenant-beta
    exp = client.get("/api/v1/analytics/requests", headers={"X-API-Key": raw_key})
    assert exp.status_code == 200
    assert exp.json()["total_items"] == 1
    assert exp.json()["items"][0]["tenant_id"] == "tenant-alpha"
    assert exp.json()["items"][0]["request_id"] == req_id

    # 3rd request within 60s exceeds rate_limit_rpm=2 -> HTTP 429
    r3 = client.post(
        "/api/v1/gateway/chat",
        headers={"X-API-Key": raw_key},
        json={"prompt": "Rate limit check", "use_cache": False},
    )
    assert r3.status_code == 429

    # Revoke key -> subsequent request rejected with 401
    rev = client.post(f"/api/v1/auth/keys/{key_id}/revoke")
    assert rev.status_code == 200
    assert rev.json()["is_active"] is False

    r4 = client.post(
        "/api/v1/gateway/chat",
        headers={"X-API-Key": raw_key},
        json={"prompt": "After revoke"},
    )
    assert r4.status_code == 401
