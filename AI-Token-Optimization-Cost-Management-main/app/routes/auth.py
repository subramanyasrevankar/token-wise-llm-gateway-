"""FastAPI routes for multi-tenant management, API key lifecycle, and user/project usage."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.security import AuthContext, generate_api_key, get_auth_context
from app.db.database import get_db
from app.models.gateway_request import GatewayRequest
from app.models.tenant import APIKey, Project, Tenant

router = APIRouter(prefix="/api/v1/auth", tags=["Multi-Tenant Auth"])


class TenantCreateRequest(BaseModel):
    tenant_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)


class TenantItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tenant_id: str
    name: str
    is_active: bool
    created_at: datetime


class ProjectCreateRequest(BaseModel):
    project_id: str = Field(..., min_length=1, max_length=64)
    tenant_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)


class ProjectItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    project_id: str
    tenant_id: str
    name: str
    created_at: datetime


class APIKeyCreateRequest(BaseModel):
    tenant_id: str = Field(..., min_length=1, max_length=64)
    user_id: str | None = Field(default=None, max_length=128)
    role: Literal["admin", "developer", "viewer"] = "developer"
    rate_limit_rpm: int = Field(default=60, ge=1, le=10000)


class APIKeyCreateResponse(BaseModel):
    id: int
    raw_key: str
    key_prefix: str
    tenant_id: str
    user_id: str | None
    role: str
    rate_limit_rpm: int
    created_at: datetime


class APIKeyItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    key_prefix: str
    tenant_id: str
    user_id: str | None
    role: str
    rate_limit_rpm: int
    is_active: bool
    created_at: datetime
    revoked_at: datetime | None


class UsageAttributionItem(BaseModel):
    scope_type: str
    scope_id: str
    request_count: int
    total_tokens: int
    total_cost: Decimal


class UsageAttributionResponse(BaseModel):
    tenants: list[TenantItem]
    projects: list[ProjectItem]
    usage: list[UsageAttributionItem]


@router.post("/tenants", response_model=TenantItem, status_code=status.HTTP_201_CREATED)
def create_tenant(payload: TenantCreateRequest, db: Session = Depends(get_db)) -> TenantItem:
    tenant = Tenant(tenant_id=payload.tenant_id, name=payload.name)
    try:
        db.add(tenant)
        db.commit()
        db.refresh(tenant)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Tenant already exists.") from exc
    return TenantItem.model_validate(tenant)


@router.post("/projects", response_model=ProjectItem, status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreateRequest, db: Session = Depends(get_db)) -> ProjectItem:
    tenant = db.query(Tenant).filter(Tenant.tenant_id == payload.tenant_id).first()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found.")
    project = Project(project_id=payload.project_id, tenant_id=payload.tenant_id, name=payload.name)
    try:
        db.add(project)
        db.commit()
        db.refresh(project)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project already exists.") from exc
    return ProjectItem.model_validate(project)


@router.post("/keys", response_model=APIKeyCreateResponse, status_code=status.HTTP_201_CREATED)
def issue_api_key(payload: APIKeyCreateRequest, db: Session = Depends(get_db)) -> APIKeyCreateResponse:
    raw_key, prefix, digest = generate_api_key()
    key = APIKey(
        key_prefix=prefix,
        key_hash=digest,
        tenant_id=payload.tenant_id,
        user_id=payload.user_id,
        role=payload.role,
        rate_limit_rpm=payload.rate_limit_rpm,
    )
    db.add(key)
    db.commit()
    db.refresh(key)
    return APIKeyCreateResponse(
        id=key.id,
        raw_key=raw_key,
        key_prefix=key.key_prefix,
        tenant_id=key.tenant_id,
        user_id=key.user_id,
        role=key.role,
        rate_limit_rpm=key.rate_limit_rpm,
        created_at=key.created_at,
    )


@router.get("/keys", response_model=list[APIKeyItem])
def list_api_keys(
    tenant_id: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[APIKeyItem]:
    query = db.query(APIKey)
    if auth.is_authenticated and auth.role != "admin":
        query = query.filter(APIKey.tenant_id == auth.tenant_id)
    elif tenant_id:
        query = query.filter(APIKey.tenant_id == tenant_id)
    return [APIKeyItem.model_validate(k) for k in query.order_by(APIKey.id.desc()).all()]


@router.post("/keys/{key_id}/revoke", response_model=APIKeyItem)
def revoke_api_key(key_id: int, db: Session = Depends(get_db)) -> APIKeyItem:
    key = db.get(APIKey, key_id)
    if key is None:
        raise HTTPException(status_code=404, detail="API key not found.")
    key.is_active = False
    key.revoked_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(key)
    return APIKeyItem.model_validate(key)


@router.get("/usage", response_model=UsageAttributionResponse)
def get_projects_and_users_usage(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> UsageAttributionResponse:
    """Return tenants, projects, and aggregated usage per user & project."""

    tenant_q = db.query(Tenant)
    proj_q = db.query(Project)
    req_q = db.query(GatewayRequest)

    if auth.is_authenticated and auth.role != "admin":
        tenant_q = tenant_q.filter(Tenant.tenant_id == auth.tenant_id)
        proj_q = proj_q.filter(Project.tenant_id == auth.tenant_id)
        req_q = req_q.filter(GatewayRequest.tenant_id == auth.tenant_id)

    rows = req_q.all()
    grouped: dict[tuple[str, str], list[GatewayRequest]] = defaultdict(list)
    for r in rows:
        grouped[("tenant", r.tenant_id)].append(r)
        if r.project_id:
            grouped[("project", r.project_id)].append(r)
        if r.user_id:
            grouped[("user", r.user_id)].append(r)

    usage = [
        UsageAttributionItem(
            scope_type=s_type,
            scope_id=s_id,
            request_count=len(group),
            total_tokens=sum(x.total_tokens for x in group),
            total_cost=sum((Decimal(str(x.estimated_cost)) for x in group), Decimal("0.000000")),
        )
        for (s_type, s_id), group in sorted(grouped.items())
    ]

    return UsageAttributionResponse(
        tenants=[TenantItem.model_validate(t) for t in tenant_q.all()],
        projects=[ProjectItem.model_validate(p) for p in proj_q.all()],
        usage=usage,
    )
