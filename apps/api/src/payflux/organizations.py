import secrets
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from payflux.auth import DB, Actor, digest
from payflux.models import Application, AuditLog, Invitation, Member, now
from payflux.permissions import require_capability
from payflux.schemas import ApplicationInput, ApplicationOutput, InviteAccept, InviteInput
from payflux.tenancy import application, create_application, membership

router = APIRouter(prefix="/api/v1", tags=["Organizations"])


@router.post(
    "/organizations/{organization_id}/applications",
    response_model=ApplicationOutput,
    status_code=201,
)
async def add_app(
    organization_id: UUID, data: ApplicationInput, user: Actor, db: DB
) -> Application:
    member = await membership(db, user.id, organization_id)
    app = await create_application(db, member, data.name, data.environment)
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action="application.created",
            resource_id=app.id,
        )
    )
    await db.commit()
    return app


@router.get("/organizations/{organization_id}/applications", response_model=list[ApplicationOutput])
async def list_apps(organization_id: UUID, user: Actor, db: DB) -> list[Application]:
    await membership(db, user.id, organization_id)
    return list(
        await db.scalars(
            select(Application)
            .where(Application.organization_id == organization_id)
            .order_by(Application.created_at)
            .limit(100)
        )
    )


@router.get(
    "/organizations/{organization_id}/applications/{application_id}",
    response_model=ApplicationOutput,
)
async def get_app(organization_id: UUID, application_id: UUID, user: Actor, db: DB) -> Application:
    member = await membership(db, user.id, organization_id)
    return await application(db, member, application_id)


@router.post("/organizations/{organization_id}/invitations", status_code=201)
async def invite(
    organization_id: UUID, data: InviteInput, user: Actor, db: DB
) -> dict[str, object]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "members.manage")
    if data.role == "admin" and member.role != "owner":
        raise HTTPException(403, "FORBIDDEN")
    token = secrets.token_urlsafe(48)
    invitation = Invitation(
        organization_id=organization_id,
        email=str(data.email).lower(),
        role=data.role,
        token_hash=digest(token),
        expires_at=now() + timedelta(days=2),
    )
    db.add(invitation)
    await db.flush()
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action="invitation.created",
            resource_id=invitation.id,
        )
    )
    await db.commit()
    # Shown once to the authorized inviter for manual delivery; never persisted in plaintext.
    return {"id": invitation.id, "token": token, "expires_at": invitation.expires_at}


@router.post("/invitations/accept", status_code=204)
async def accept_invite(data: InviteAccept, user: Actor, db: DB) -> None:
    invitation = await db.scalar(
        select(Invitation).where(Invitation.token_hash == digest(data.token)).with_for_update()
    )
    if (
        invitation is None
        or invitation.email != user.email
        or invitation.accepted_at is not None
        or invitation.expires_at <= now()
    ):
        raise HTTPException(400, "INVITATION_INVALID")
    await db.execute(
        insert(Member)
        .values(organization_id=invitation.organization_id, user_id=user.id, role=invitation.role)
        .on_conflict_do_nothing()
    )
    invitation.accepted_at = now()
    db.add(
        AuditLog(
            organization_id=invitation.organization_id,
            actor_id=user.id,
            action="invitation.accepted",
            resource_id=invitation.id,
        )
    )
    await db.commit()
