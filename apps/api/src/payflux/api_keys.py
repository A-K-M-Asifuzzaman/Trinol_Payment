import secrets
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from payflux.auth import DB, Actor, bearer, digest, limit_requests
from payflux.config import settings
from payflux.models import ApiKey, ApiRequestLog, Application, AuditLog, now
from payflux.permissions import require_capability
from payflux.schemas import Input
from payflux.tenancy import application, membership

router = APIRouter(prefix="/api/v1", tags=["API keys"])
SCOPES = frozenset(
    {"orders.read", "orders.write", "payments.read", "transactions.read", "webhooks.manage"}
)


class ApiKeyInput(Input):
    name: str = Field(min_length=1, max_length=120)
    scopes: set[
        Literal[
            "orders.read", "orders.write", "payments.read", "transactions.read", "webhooks.manage"
        ]
    ]
    expires_in_days: int | None = Field(default=None, strict=True, ge=1, le=365)


class ApiKeyOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    prefix: str
    scopes: list[str]
    created_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    last_used_ip: str | None


class ApiRequestLogOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    api_key_id: UUID
    request_id: str
    method: str
    path: str
    ip_address: str | None
    created_at: datetime


async def current_api_key(
    request: Request,
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> ApiKey:
    if credentials is None or not credentials.credentials.startswith(("pf_test_", "pf_live_")):
        raise HTTPException(401, "API_KEY_INVALID")
    secret = credentials.credentials
    key = await db.scalar(
        select(ApiKey).where(ApiKey.prefix == secret[:16], ApiKey.key_hash == digest(secret))
    )
    if key is None or key.revoked_at or (key.expires_at and key.expires_at <= now()):
        raise HTTPException(401, "API_KEY_INVALID")
    app = await db.scalar(
        select(Application).where(
            Application.id == key.application_id,
            Application.organization_id == key.organization_id,
        )
    )
    if app is None or not secret.startswith(f"pf_{app.environment}_"):
        raise HTTPException(401, "API_KEY_INVALID")
    peer = request.client.host if request.client else "unknown"
    await limit_requests(request, db, "api", settings.api_attempts_per_minute, f"{key.id}:{peer}")
    key.last_used_at = now()
    key.last_used_ip = request.client.host if request.client else None
    db.add(
        ApiRequestLog(
            organization_id=key.organization_id,
            application_id=key.application_id,
            api_key_id=key.id,
            request_id=request.state.request_id,
            method=request.method,
            path=request.url.path,
            ip_address=key.last_used_ip,
        )
    )
    await db.commit()
    return key


ApiKeyActor = Annotated[ApiKey, Depends(current_api_key)]


def require_scope(key: ApiKey, scope: str) -> None:
    if scope not in key.scopes:
        raise HTTPException(403, "API_KEY_SCOPE_REQUIRED")


@router.post(
    "/organizations/{organization_id}/applications/{application_id}/api-keys",
    status_code=201,
)
async def create_api_key(
    organization_id: UUID,
    application_id: UUID,
    data: ApiKeyInput,
    user: Actor,
    db: DB,
) -> dict[str, object]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "api_keys.manage")
    app = await application(db, member, application_id)
    secret = f"pf_{app.environment}_{secrets.token_urlsafe(32)}"
    key = ApiKey(
        organization_id=organization_id,
        application_id=application_id,
        created_by=user.id,
        name=data.name,
        prefix=secret[:16],
        key_hash=digest(secret),
        scopes=sorted(data.scopes),
        expires_at=now() + timedelta(days=data.expires_in_days) if data.expires_in_days else None,
    )
    db.add(key)
    await db.flush()
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action="api_key.created",
            resource_id=key.id,
        )
    )
    await db.commit()
    return {**ApiKeyOutput.model_validate(key).model_dump(), "secret": secret}


@router.get(
    "/organizations/{organization_id}/applications/{application_id}/api-keys",
    response_model=list[ApiKeyOutput],
)
async def list_api_keys(
    organization_id: UUID, application_id: UUID, user: Actor, db: DB
) -> list[ApiKey]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "api_keys.manage")
    await application(db, member, application_id)
    return list(
        await db.scalars(
            select(ApiKey)
            .where(
                ApiKey.organization_id == organization_id,
                ApiKey.application_id == application_id,
            )
            .order_by(ApiKey.created_at.desc())
        )
    )


@router.get(
    "/organizations/{organization_id}/applications/{application_id}/api-logs",
    response_model=list[ApiRequestLogOutput],
)
async def list_api_logs(
    organization_id: UUID,
    application_id: UUID,
    user: Actor,
    db: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ApiRequestLog]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "api_keys.manage")
    await application(db, member, application_id)
    return list(
        await db.scalars(
            select(ApiRequestLog)
            .where(
                ApiRequestLog.organization_id == organization_id,
                ApiRequestLog.application_id == application_id,
            )
            .order_by(ApiRequestLog.created_at.desc(), ApiRequestLog.id)
            .limit(limit)
        )
    )


@router.post(
    "/organizations/{organization_id}/applications/{application_id}/api-keys/{key_id}/revoke",
    status_code=204,
)
async def revoke_api_key(
    organization_id: UUID, application_id: UUID, key_id: UUID, user: Actor, db: DB
) -> None:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "api_keys.manage")
    await application(db, member, application_id)
    key = await db.scalar(
        select(ApiKey)
        .where(
            ApiKey.id == key_id,
            ApiKey.organization_id == organization_id,
            ApiKey.application_id == application_id,
        )
        .with_for_update()
    )
    if key is None:
        raise HTTPException(404, "API_KEY_NOT_FOUND")
    if key.revoked_at is None:
        key.revoked_at = now()
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_id=user.id,
                action="api_key.revoked",
                resource_id=key.id,
            )
        )
    await db.commit()
