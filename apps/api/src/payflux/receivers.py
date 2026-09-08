from dataclasses import asdict
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from payflux.auth import DB, Actor
from payflux.models import AuditLog, ReceiverAccount
from payflux.permissions import require_capability
from payflux.privacy import encrypt, phone_fingerprint
from payflux.providers import PROVIDERS, Provider, normalize_phone
from payflux.schemas import Input
from payflux.tenancy import membership

router = APIRouter(prefix="/api/v1", tags=["Personal receivers"])


class ReceiverInput(Input):
    label: str = Field(min_length=1, max_length=120)
    provider: Provider
    phone: str = Field(max_length=32)
    environment: Literal["test", "live"] = "test"
    priority: int = Field(default=0, strict=True, ge=0, le=100)
    soft_daily_limit_minor: int | None = Field(default=None, strict=True, gt=0, le=1000000000000)

    @field_validator("phone")
    @classmethod
    def phone_value(cls, value: str) -> str:
        return normalize_phone(value)


class ReceiverOutput(Input):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    provider: str
    label: str
    environment: str
    last4: str
    status: str
    account_type: str
    confirmation_method: str
    priority: int
    soft_daily_limit_minor: int | None


@router.get("/providers")
async def providers() -> dict[str, object]:
    return {provider: asdict(capabilities) for provider, capabilities in PROVIDERS.items()}


@router.post(
    "/organizations/{organization_id}/receivers", response_model=ReceiverOutput, status_code=201
)
async def create_receiver(
    organization_id: UUID, data: ReceiverInput, user: Actor, db: DB
) -> ReceiverAccount:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "receivers.manage")
    receiver = ReceiverAccount(
        organization_id=member.organization_id,
        **data.model_dump(exclude={"phone"}),
        phone_encrypted=encrypt(data.phone),
        phone_hash=phone_fingerprint(data.phone),
        last4=data.phone[-4:],
    )
    db.add(receiver)
    try:
        await db.flush()
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_id=user.id,
                action="receiver.created",
                resource_id=receiver.id,
            )
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "RECEIVER_DUPLICATE") from exc
    return receiver


@router.get("/organizations/{organization_id}/receivers", response_model=list[ReceiverOutput])
async def list_receivers(
    organization_id: UUID, user: Actor, db: DB, environment: Literal["test", "live"] = "test"
) -> list[ReceiverAccount]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "payments.read")
    return list(
        await db.scalars(
            select(ReceiverAccount)
            .where(
                ReceiverAccount.organization_id == organization_id,
                ReceiverAccount.environment == environment,
            )
            .order_by(ReceiverAccount.priority.desc(), ReceiverAccount.created_at)
            .limit(100)
        )
    )


@router.post("/organizations/{organization_id}/receivers/{receiver_id}/disable", status_code=204)
async def disable_receiver(organization_id: UUID, receiver_id: UUID, user: Actor, db: DB) -> None:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "receivers.manage")
    receiver = await db.scalar(
        select(ReceiverAccount)
        .where(
            ReceiverAccount.organization_id == organization_id, ReceiverAccount.id == receiver_id
        )
        .with_for_update()
    )
    if receiver is None:
        raise HTTPException(404, "RECEIVER_NOT_FOUND")
    receiver.status = "DISABLED"
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action="receiver.disabled",
            resource_id=receiver.id,
        )
    )
    await db.commit()
