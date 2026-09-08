from uuid import uuid4

import pytest
from fastapi import HTTPException
from payflux.models import Application, Member, Organization, User
from payflux.permissions import require_capability
from payflux.tenancy import application, create_application, membership
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


async def test_tenant_scope_and_role(db: AsyncSession) -> None:
    first, other = Organization(name="First"), Organization(name="Other")
    user = User(email=f"{uuid4()}@example.com", password_hash="test-hash")
    db.add_all([first, other, user])
    await db.flush()
    owner = Member(organization_id=first.id, user_id=user.id, role="owner")
    db.add(owner)
    await db.flush()
    own_app = await create_application(db, owner, "Store", "test")
    foreign_app = Application(organization_id=other.id, name="Other", environment="test")
    db.add(foreign_app)
    await db.flush()
    assert await membership(db, user.id, first.id) == owner
    assert await application(db, owner, own_app.id) == own_app
    with pytest.raises(HTTPException) as denied:
        await membership(db, user.id, other.id)
    assert denied.value.status_code == 403
    with pytest.raises(HTTPException) as hidden:
        await application(db, owner, foreign_app.id)
    assert hidden.value.status_code == 404
    owner.role = "viewer"
    with pytest.raises(HTTPException):
        await create_application(db, owner, "Forbidden", "live")


async def test_database_rejects_invalid_environment(db: AsyncSession) -> None:
    org = Organization(name="Constraint test")
    db.add(org)
    await db.flush()
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(Application(organization_id=org.id, name="Store", environment="oops"))
            await db.flush()


def test_capabilities_fail_closed() -> None:
    require_capability("finance", "transactions.review")
    for role in ["unknown", "viewer", "support", "developer"]:
        with pytest.raises(HTTPException):
            require_capability(role, "members.manage")
