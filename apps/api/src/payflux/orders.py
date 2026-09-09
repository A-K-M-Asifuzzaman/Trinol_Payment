import hashlib
import json
from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, JsonValue, computed_field, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from payflux.auth import DB, Actor
from payflux.config import settings
from payflux.models import AuditLog, Order, now
from payflux.permissions import require_capability
from payflux.privacy import validate_metadata
from payflux.providers import Provider
from payflux.schemas import Input
from payflux.tenancy import application, membership

router = APIRouter(
    prefix="/api/v1/organizations/{organization_id}/applications/{application_id}/orders",
    tags=["Orders"],
)


class OrderInput(Input):
    amount_minor: int = Field(strict=True, gt=0, le=1000000000000)
    description: str | None = Field(default=None, max_length=500)
    reference: str | None = Field(default=None, max_length=128)
    payment_reference: str | None = Field(default=None, min_length=1, max_length=64)
    preferred_provider: Provider | None = None
    expires_in_seconds: int = Field(default=1800, strict=True, ge=300, le=86400)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def metadata_limits(cls, value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        return validate_metadata(value)

    @field_validator("payment_reference")
    @classmethod
    def reference_case(cls, value: str | None) -> str | None:
        return value.upper() if value else value


class OrderOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    public_id: UUID
    application_id: UUID
    amount_minor: int
    currency: str
    status: str
    reference: str | None
    payment_reference: str | None
    preferred_provider: str | None
    description: str | None
    created_at: datetime
    expires_at: datetime

    @computed_field
    def checkout_url(self) -> str:
        return f"{settings.public_web_url.rstrip('/')}/pay/{self.public_id}"


async def persist_order(
    db: DB,
    organization_id: UUID,
    application_id: UUID,
    data: OrderInput,
    idempotency_key: str,
    actor_id: UUID | None,
) -> Order:
    request_hash = hashlib.sha256(
        json.dumps(data.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    order = await db.scalar(
        insert(Order)
        .values(
            organization_id=organization_id,
            application_id=application_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            **data.model_dump(exclude={"metadata", "expires_in_seconds"}),
            safe_metadata=data.metadata,
            expires_at=now() + timedelta(seconds=data.expires_in_seconds),
        )
        .on_conflict_do_nothing(index_elements=[Order.application_id, Order.idempotency_key])
        .returning(Order)
    )
    if order is None:
        order = await db.scalar(
            select(Order).where(
                Order.organization_id == organization_id,
                Order.application_id == application_id,
                Order.idempotency_key == idempotency_key,
            )
        )
        if order is None or order.request_hash != request_hash:
            raise HTTPException(409, "IDEMPOTENCY_CONFLICT")
    else:
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_id=actor_id,
                action="order.created",
                resource_id=order.id,
            )
        )
    await db.commit()
    return order


TRANSITIONS: dict[str, frozenset[str]] = {
    "CREATED": frozenset({"AWAITING_PAYMENT", "CANCELLED", "EXPIRED", "FAILED"}),
    "AWAITING_PAYMENT": frozenset({"CANDIDATE_FOUND", "CANCELLED", "EXPIRED", "MANUAL_REVIEW"}),
    "CANDIDATE_FOUND": frozenset({"VERIFYING", "MANUAL_REVIEW", "EXPIRED"}),
    "VERIFYING": frozenset({"CONFIRMED", "MANUAL_REVIEW", "EXPIRED"}),
    "MANUAL_REVIEW": frozenset({"VERIFYING", "CANCELLED", "EXPIRED"}),
}


def transition(order: Order, target: str) -> None:
    if target not in TRANSITIONS.get(order.status, frozenset()):
        raise HTTPException(409, "ORDER_STATE_CONFLICT")
    order.status = target


@router.post("", response_model=OrderOutput, status_code=201)
async def create_order(
    organization_id: UUID,
    application_id: UUID,
    data: OrderInput,
    user: Actor,
    db: DB,
    idempotency_key: Annotated[
        str, Header(min_length=1, max_length=128, pattern=r"^[\x21-\x7e]+$")
    ],
) -> Order:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "orders.write")
    app = await application(db, member, application_id)
    return await persist_order(db, member.organization_id, app.id, data, idempotency_key, user.id)


@router.get("", response_model=list[OrderOutput])
async def list_orders(
    organization_id: UUID,
    application_id: UUID,
    user: Actor,
    db: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[Order]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "payments.read")
    await application(db, member, application_id)
    return list(
        await db.scalars(
            select(Order)
            .where(Order.organization_id == organization_id, Order.application_id == application_id)
            .order_by(Order.created_at.desc(), Order.id)
            .limit(limit)
            .offset(offset)
        )
    )


@router.get("/{order_id}", response_model=OrderOutput)
async def get_order(
    organization_id: UUID, application_id: UUID, order_id: UUID, user: Actor, db: DB
) -> Order:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "payments.read")
    await application(db, member, application_id)
    order = await db.scalar(
        select(Order).where(
            Order.organization_id == organization_id,
            Order.application_id == application_id,
            Order.id == order_id,
        )
    )
    if order is None:
        raise HTTPException(404, "ORDER_NOT_FOUND")
    return order


@router.post("/{order_id}/cancel", response_model=OrderOutput)
async def cancel_order(
    organization_id: UUID, application_id: UUID, order_id: UUID, user: Actor, db: DB
) -> Order:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "orders.write")
    await application(db, member, application_id)
    order = await db.scalar(
        select(Order)
        .where(
            Order.organization_id == organization_id,
            Order.application_id == application_id,
            Order.id == order_id,
        )
        .with_for_update()
    )
    if order is None:
        raise HTTPException(404, "ORDER_NOT_FOUND")
    if order.status == "CONFIRMED":
        raise HTTPException(409, "ORDER_ALREADY_CONFIRMED")
    if order.status == "CANCELLED":
        return order
    if order.expires_at <= now():
        raise HTTPException(409, "ORDER_EXPIRED")
    transition(order, "CANCELLED")
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action="order.cancelled",
            resource_id=order.id,
        )
    )
    await db.commit()
    return order
