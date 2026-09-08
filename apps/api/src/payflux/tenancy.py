from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from payflux.models import Application, Member
from payflux.permissions import require_capability


async def membership(db: AsyncSession, user_id: UUID, organization_id: UUID) -> Member:
    member = await db.get(Member, (organization_id, user_id))
    if member is None:
        raise HTTPException(403, "FORBIDDEN")
    return member


async def application(db: AsyncSession, member: Member, application_id: UUID) -> Application:
    result = await db.scalar(
        select(Application).where(
            Application.id == application_id, Application.organization_id == member.organization_id
        )
    )
    if result is None:
        raise HTTPException(404, "APPLICATION_NOT_FOUND")
    return result


async def create_application(
    db: AsyncSession, member: Member, name: str, environment: str
) -> Application:
    require_capability(member.role, "applications.manage")
    app = Application(organization_id=member.organization_id, name=name, environment=environment)
    db.add(app)
    await db.flush()
    return app
