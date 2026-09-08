from datetime import timedelta
from uuid import uuid4

import pytest
from httpx import AsyncClient
from payflux.auth import digest
from payflux.config import settings
from payflux.models import Invitation, User, UserSession, now
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

PASSWORD = "correct horse battery staple"


async def register(client: AsyncClient) -> tuple[dict[str, str], str, str]:
    email = f"{uuid4()}@example.com"
    result = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "organization_name": "Test shop"},
    )
    assert result.status_code == 201, result.text
    pair = result.json()
    headers = {"Authorization": f"Bearer {pair['access_token']}"}
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    return pair, email, me.json()["organizations"][0]["id"]


def auth(pair: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {pair['access_token']}"}


async def test_registration_login_tenant_boundary(client: AsyncClient, db: AsyncSession) -> None:
    first, email, org = await register(client)
    second, _, other_org = await register(client)
    saved = await db.scalar(select(User).where(User.email == email))
    assert saved and saved.password_hash.startswith("$argon2id$")
    assert PASSWORD not in saved.password_hash
    login = await client.post(
        "/api/v1/auth/login", json={"email": email.upper(), "password": PASSWORD}
    )
    assert login.status_code == 200
    failed = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": "wrong-password"}
    )
    assert failed.status_code == 401
    create = await client.post(
        f"/api/v1/organizations/{org}/applications",
        headers=auth(first),
        json={"name": "Store", "environment": "test"},
    )
    assert create.status_code == 201, create.text
    app_id = create.json()["id"]
    denied = await client.get(f"/api/v1/organizations/{org}/applications", headers=auth(second))
    assert denied.status_code == 403
    hidden = await client.get(
        f"/api/v1/organizations/{other_org}/applications/{app_id}", headers=auth(second)
    )
    assert hidden.status_code == 404
    forged = await client.post(
        f"/api/v1/organizations/{org}/applications",
        headers=auth(first),
        json={"name": "Forged", "organization_id": other_org},
    )
    assert forged.status_code == 422


async def test_rotation_and_reuse_revoke_family(client: AsyncClient, db: AsyncSession) -> None:
    original, _, _ = await register(client)
    rotated = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": original["refresh_token"]}
    )
    assert rotated.status_code == 200, rotated.text
    current = rotated.json()
    assert current["refresh_token"] != original["refresh_token"]
    assert (await client.get("/api/v1/auth/me", headers=auth(original))).status_code == 401
    assert (await client.get("/api/v1/auth/me", headers=auth(current))).status_code == 200
    saved = await db.scalar(
        select(UserSession).where(UserSession.refresh_hash == digest(current["refresh_token"]))
    )
    assert saved and saved.refresh_hash != current["refresh_token"]
    replay = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": original["refresh_token"]}
    )
    assert replay.status_code == 401
    assert (await client.get("/api/v1/auth/me", headers=auth(current))).status_code == 401


async def test_expiry_and_logout_all(client: AsyncClient, db: AsyncSession) -> None:
    first, email, _ = await register(client)
    second = (
        await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    ).json()
    sessions = await client.get("/api/v1/auth/sessions", headers=auth(first))
    assert len(sessions.json()) == 2
    assert "hash" not in sessions.text and "token" not in sessions.text
    assert (await client.post("/api/v1/auth/logout-all", headers=auth(first))).status_code == 204
    for pair in [first, second]:
        assert (await client.get("/api/v1/auth/me", headers=auth(pair))).status_code == 401
        assert (
            await client.post("/api/v1/auth/refresh", json={"refresh_token": pair["refresh_token"]})
        ).status_code == 401
    fresh = (
        await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    ).json()
    session = await db.scalar(
        select(UserSession).where(UserSession.refresh_hash == digest(fresh["refresh_token"]))
    )
    assert session
    session.expires_at = now() - timedelta(seconds=1)
    await db.flush()
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": fresh["refresh_token"]})
    ).status_code == 401


async def test_single_use_email_bound_invitation(client: AsyncClient, db: AsyncSession) -> None:
    owner, _, org = await register(client)
    recipient, email, _ = await register(client)
    invite = await client.post(
        f"/api/v1/organizations/{org}/invitations",
        headers=auth(owner),
        json={"email": email, "role": "viewer"},
    )
    assert invite.status_code == 201, invite.text
    token = invite.json()["token"]
    assert (
        await client.post("/api/v1/invitations/accept", headers=auth(owner), json={"token": token})
    ).status_code == 400
    assert (
        await client.post(
            "/api/v1/invitations/accept", headers=auth(recipient), json={"token": token}
        )
    ).status_code == 204
    assert (
        await client.post(
            "/api/v1/invitations/accept", headers=auth(recipient), json={"token": token}
        )
    ).status_code == 400
    denied = await client.post(
        f"/api/v1/organizations/{org}/applications",
        headers=auth(recipient),
        json={"name": "Denied"},
    )
    assert denied.status_code == 403
    invitation = await db.scalar(select(Invitation).where(Invitation.token_hash == digest(token)))
    assert invitation and invitation.accepted_at


async def test_auth_limit_and_validation_privacy(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    invalid = await client.post(
        "/api/v1/auth/register", json={"email": "invalid", "password": "secret"}
    )
    assert invalid.status_code == 422
    assert "secret" not in invalid.text
    monkeypatch.setattr(settings, "auth_attempts_per_minute", 1)
    denied = await client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )
    assert denied.status_code == 429
