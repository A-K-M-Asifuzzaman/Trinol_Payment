import hashlib
import secrets
import time
from datetime import timedelta
from typing import Annotated
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from payflux.config import settings
from payflux.db import get_db
from payflux.models import AuditLog, Member, Organization, RateLimit, User, UserSession, now
from payflux.schemas import Credentials, Refresh, Registration, TokenPair

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
DB = Annotated[AsyncSession, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_urlsafe(32))


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def signing_key() -> str:
    secret = settings.jwt_secret
    if secret is None or len(secret.get_secret_value()) < 32:
        raise HTTPException(503, "AUTH_NOT_CONFIGURED")
    return secret.get_secret_value()


async def auth_limit(request: Request, db: DB) -> None:
    await limit_requests(request, db, "auth", settings.auth_attempts_per_minute)


async def limit_requests(
    request: Request,
    db: AsyncSession,
    namespace: str,
    maximum: int,
    identity: str | None = None,
) -> None:
    bucket = int(time.time()) // 60
    # ponytail: direct-peer limit; use verified proxy identities before multi-merchant scale.
    peer = request.client.host if request.client else "unknown"
    key = digest(f"{namespace}:{identity or peer}")
    statement = insert(RateLimit).values(key=key, bucket=bucket, attempts=1)
    count = await db.scalar(
        statement.on_conflict_do_update(
            index_elements=[RateLimit.key, RateLimit.bucket],
            set_={"attempts": RateLimit.attempts + 1},
        ).returning(RateLimit.attempts)
    )
    await db.execute(delete(RateLimit).where(RateLimit.bucket < bucket - 2))
    await db.commit()
    if count is not None and count > maximum:
        raise HTTPException(429, "RATE_LIMITED")


async def issue_session(db: AsyncSession, user: User, family_id: UUID | None = None) -> TokenPair:
    key = signing_key()
    refresh = secrets.token_urlsafe(48)
    session = UserSession(
        user_id=user.id,
        refresh_hash=digest(refresh),
        expires_at=now() + timedelta(seconds=settings.refresh_ttl_seconds),
    )
    if family_id:
        session.family_id = family_id
    db.add(session)
    await db.flush()
    issued = now()
    access = jwt.encode(
        {
            "sub": str(user.id),
            "sid": str(session.id),
            "iat": issued,
            "exp": issued + timedelta(seconds=settings.access_ttl_seconds),
            "iss": "trinol-payment",
            "aud": "trinol-api",
        },
        key,
        algorithm="HS256",
    )
    return TokenPair(
        access_token=access, refresh_token=refresh, expires_in=settings.access_ttl_seconds
    )


async def current_user(
    db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> User:
    if credentials is None:
        raise HTTPException(401, "AUTH_INVALID")
    try:
        payload = jwt.decode(
            credentials.credentials,
            signing_key(),
            algorithms=["HS256"],
            issuer="trinol-payment",
            audience="trinol-api",
            options={"require": ["exp", "iat", "sub", "sid", "iss", "aud"]},
        )
        user_id, session_id = UUID(payload["sub"]), UUID(payload["sid"])
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError) as exc:
        raise HTTPException(401, "AUTH_INVALID") from exc
    session = await db.get(UserSession, session_id)
    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
        or session.used_at is not None
        or session.expires_at <= now()
    ):
        raise HTTPException(401, "AUTH_INVALID")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(401, "AUTH_INVALID")
    return user


Actor = Annotated[User, Depends(current_user)]


@router.post(
    "/register", response_model=TokenPair, status_code=201, dependencies=[Depends(auth_limit)]
)
async def register(data: Registration, db: DB) -> TokenPair:
    signing_key()
    user = User(
        email=str(data.email), password_hash=await run_in_threadpool(hasher.hash, data.password)
    )
    org = Organization(name=data.organization_name)
    db.add_all([user, org])
    try:
        await db.flush()
        db.add(Member(organization_id=org.id, user_id=user.id, role="owner"))
        db.add(
            AuditLog(
                organization_id=org.id,
                actor_id=user.id,
                action="organization.created",
                resource_id=org.id,
            )
        )
        pair = await issue_session(db, user)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "REGISTRATION_CONFLICT") from exc
    return pair


@router.post("/login", response_model=TokenPair, dependencies=[Depends(auth_limit)])
async def login(data: Credentials, db: DB) -> TokenPair:
    user = await db.scalar(select(User).where(User.email == str(data.email)).with_for_update())
    valid = False
    try:
        valid = await run_in_threadpool(
            hasher.verify, user.password_hash if user else dummy_hash, data.password
        )
    except (VerificationError, InvalidHashError):
        pass
    if not valid or user is None:
        raise HTTPException(401, "AUTH_INVALID")
    pair = await issue_session(db, user)
    db.add(AuditLog(actor_id=user.id, action="auth.login", resource_id=user.id))
    await db.commit()
    return pair


@router.post("/refresh", response_model=TokenPair, dependencies=[Depends(auth_limit)])
async def refresh(data: Refresh, db: DB) -> TokenPair:
    session = await db.scalar(
        select(UserSession).where(UserSession.refresh_hash == digest(data.refresh_token))
    )
    if session is None:
        raise HTTPException(401, "AUTH_INVALID")
    # Serialize refresh and revocation for this user, including concurrent family reuse.
    user = await db.scalar(select(User).where(User.id == session.user_id).with_for_update())
    await db.refresh(session)
    if user is None or session.revoked_at is not None or session.expires_at <= now():
        raise HTTPException(401, "AUTH_INVALID")
    if session.used_at is not None:
        await db.execute(
            update(UserSession)
            .where(UserSession.family_id == session.family_id)
            .values(revoked_at=now())
        )
        db.add(
            AuditLog(actor_id=user.id, action="auth.refresh_reuse", resource_id=session.family_id)
        )
        await db.commit()
        raise HTTPException(401, "AUTH_INVALID")
    session.used_at = now()
    pair = await issue_session(db, user, session.family_id)
    await db.commit()
    return pair


@router.post("/logout", status_code=204)
async def logout(data: Refresh, user: Actor, db: DB) -> None:
    await db.scalar(select(User).where(User.id == user.id).with_for_update())
    session = await db.scalar(
        select(UserSession).where(
            UserSession.refresh_hash == digest(data.refresh_token), UserSession.user_id == user.id
        )
    )
    if session is None:
        raise HTTPException(401, "AUTH_INVALID")
    await db.execute(
        update(UserSession)
        .where(UserSession.family_id == session.family_id)
        .values(revoked_at=now())
    )
    db.add(AuditLog(actor_id=user.id, action="auth.logout", resource_id=session.family_id))
    await db.commit()


@router.post("/logout-all", status_code=204)
async def logout_all(user: Actor, db: DB) -> None:
    await db.scalar(select(User).where(User.id == user.id).with_for_update())
    await db.execute(
        update(UserSession).where(UserSession.user_id == user.id).values(revoked_at=now())
    )
    db.add(AuditLog(actor_id=user.id, action="auth.logout_all", resource_id=user.id))
    await db.commit()


@router.get("/me")
async def me(user: Actor, db: DB) -> dict[str, object]:
    rows = (
        await db.execute(
            select(Organization, Member.role).join(Member).where(Member.user_id == user.id)
        )
    ).all()
    return {
        "id": user.id,
        "email": user.email,
        "email_verified": user.email_verified_at is not None,
        "organizations": [{"id": org.id, "name": org.name, "role": role} for org, role in rows],
    }


@router.get("/sessions")
async def sessions(user: Actor, db: DB) -> list[dict[str, object]]:
    rows = await db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
            UserSession.used_at.is_(None),
            UserSession.expires_at > now(),
        )
        .order_by(UserSession.created_at.desc())
    )
    return [
        {"id": row.id, "created_at": row.created_at, "expires_at": row.expires_at} for row in rows
    ]
