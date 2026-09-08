import asyncio
import os
from uuid import uuid4

import pytest
from fastapi import HTTPException
from payflux.auth import issue_session, refresh
from payflux.config import settings
from payflux.models import Application, AuditLog, Member, Order, Organization, User, UserSession
from payflux.orders import OrderInput, create_order
from payflux.schemas import Refresh, TokenPair
from pydantic import SecretStr
from sqlalchemy import delete, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


async def test_concurrent_order_idempotency_and_refresh_reuse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = os.environ.get("PAYFLUX_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires PostgreSQL test database")
    assert (make_url(url).database or "").endswith("_test")
    monkeypatch.setattr(settings, "jwt_secret", SecretStr("race-test-" + "x" * 48))
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    user_id, org_id, app_id = uuid4(), uuid4(), uuid4()
    try:
        async with factory() as db:
            user = User(id=user_id, email=f"{user_id}@example.com", password_hash="unused")
            db.add_all([user, Organization(id=org_id, name="Concurrency")])
            await db.flush()
            db.add_all(
                [
                    Member(organization_id=org_id, user_id=user_id, role="owner"),
                    Application(
                        id=app_id, organization_id=org_id, name="Store", environment="test"
                    ),
                ]
            )
            pair = await issue_session(db, user)
            await db.commit()

        async def submit(amount: int) -> str:
            async with factory() as db:
                actor = await db.get(User, user_id)
                assert actor
                try:
                    order = await create_order(
                        org_id, app_id, OrderInput(amount_minor=amount), actor, db, "concurrent-key"
                    )
                    return str(order.id)
                except HTTPException as exc:
                    return str(exc.detail)

        results = await asyncio.gather(submit(50000), submit(50000), submit(50000))
        assert len(set(results)) == 1
        assert results[0] != "IDEMPOTENCY_CONFLICT"
        assert await submit(50001) == "IDEMPOTENCY_CONFLICT"
        async with factory() as db:
            assert (
                await db.scalar(
                    select(func.count()).select_from(Order).where(Order.application_id == app_id)
                )
                == 1
            )
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(AuditLog)
                    .where(AuditLog.organization_id == org_id, AuditLog.action == "order.created")
                )
                == 1
            )

        async def rotate() -> TokenPair | str:
            async with factory() as db:
                try:
                    return await refresh(Refresh(refresh_token=pair.refresh_token), db)
                except HTTPException as exc:
                    return str(exc.detail)

        rotations = await asyncio.gather(rotate(), rotate())
        assert sum(isinstance(result, TokenPair) for result in rotations) == 1
        assert "AUTH_INVALID" in rotations
        async with factory() as db:
            sessions = list(
                await db.scalars(select(UserSession).where(UserSession.user_id == user_id))
            )
            assert len(sessions) == 2
            assert all(session.revoked_at is not None for session in sessions)
    finally:
        async with factory() as db:
            await db.execute(delete(Order).where(Order.application_id == app_id))
            await db.execute(delete(AuditLog).where(AuditLog.actor_id == user_id))
            await db.execute(delete(UserSession).where(UserSession.user_id == user_id))
            await db.execute(delete(Member).where(Member.user_id == user_id))
            await db.execute(delete(Application).where(Application.id == app_id))
            await db.execute(delete(User).where(User.id == user_id))
            await db.execute(delete(Organization).where(Organization.id == org_id))
            await db.commit()
        await engine.dispose()
