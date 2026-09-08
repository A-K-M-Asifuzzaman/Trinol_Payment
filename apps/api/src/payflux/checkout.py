import asyncio
import json
import secrets
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import Field, field_validator
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from payflux.auth import DB, digest, limit_requests
from payflux.config import settings
from payflux.db import session_factory
from payflux.models import (
    Application,
    AuditLog,
    CheckoutSession,
    Device,
    DeviceReceiver,
    Order,
    ReceiverAccount,
    now,
)
from payflux.orders import transition
from payflux.privacy import decrypt, encrypt, phone_fingerprint
from payflux.providers import Provider, normalize_phone
from payflux.schemas import Input


async def checkout_limit(request: Request, db: DB) -> None:
    await limit_requests(request, db, "checkout", 120)


router = APIRouter(
    prefix="/api/v1/checkout", tags=["Hosted checkout"], dependencies=[Depends(checkout_limit)]
)
TERMINAL = {"CONFIRMED", "CANCELLED", "EXPIRED", "FAILED"}


class SenderInput(Input):
    provider: Provider
    sender: str = Field(min_length=11, max_length=32)

    @field_validator("sender")
    @classmethod
    def normalized(cls, value: str) -> str:
        return normalize_phone(value)


def healthy_device() -> ColumnElement[bool]:
    return exists(
        select(Device.id)
        .join(
            DeviceReceiver,
            (DeviceReceiver.device_id == Device.id)
            & (DeviceReceiver.organization_id == Device.organization_id),
        )
        .where(
            DeviceReceiver.receiver_id == ReceiverAccount.id,
            DeviceReceiver.organization_id == ReceiverAccount.organization_id,
            Device.status == "ACTIVE",
            Device.background_ready.is_(True),
            Device.last_seen_at >= now() - timedelta(seconds=settings.device_online_seconds),
        )
    )


def visible_status(order: Order) -> str:
    if order.status not in TERMINAL and order.expires_at <= now():
        return "EXPIRED"
    return order.status


async def find_order(db: AsyncSession, public_id: UUID, lock: bool = False) -> Order:
    query = (
        select(Order, Application.environment)
        .join(
            Application,
            (Application.id == Order.application_id)
            & (Application.organization_id == Order.organization_id),
        )
        .where(Order.public_id == public_id)
    )
    if lock:
        query = query.with_for_update(of=Order)
    row = (await db.execute(query)).first()
    if row is None:
        raise HTTPException(404, "ORDER_NOT_FOUND")
    order, environment = row
    # Enable live checkout only after signed ingestion and atomic confirmation ship.
    if environment == "live":
        raise HTTPException(403, "FEATURE_DISABLED")
    return cast(Order, order)


async def checkout_view(db: AsyncSession, order: Order) -> dict[str, object]:
    app = await db.scalar(
        select(Application).where(
            Application.id == order.application_id,
            Application.organization_id == order.organization_id,
        )
    )
    if app is None:
        raise HTTPException(404, "ORDER_NOT_FOUND")
    status = visible_status(order)
    receiver = None
    if order.receiver_id and status not in TERMINAL:
        receiver = await db.scalar(
            select(ReceiverAccount).where(
                ReceiverAccount.id == order.receiver_id,
                ReceiverAccount.organization_id == order.organization_id,
                ReceiverAccount.environment == app.environment,
                ReceiverAccount.status == "ACTIVE",
                healthy_device(),
            )
        )
    providers = list(
        await db.scalars(
            select(ReceiverAccount.provider)
            .where(
                ReceiverAccount.organization_id == order.organization_id,
                ReceiverAccount.environment == app.environment,
                ReceiverAccount.status == "ACTIVE",
                healthy_device(),
            )
            .distinct()
        )
    )
    return {
        "public_id": str(order.public_id),
        "merchant_name": app.name,
        "amount_minor": order.amount_minor,
        "currency": order.currency,
        "status": status,
        "expires_at": order.expires_at.isoformat(),
        "server_time": now().isoformat(),
        "environment": app.environment,
        "reference": order.reference,
        "preferred_provider": order.preferred_provider,
        "available_providers": providers if status not in TERMINAL else [],
        "receiver": {
            "provider": receiver.provider,
            "phone": decrypt(receiver.phone_encrypted),
            "account_type": receiver.account_type,
        }
        if receiver
        else None,
        "sender_submitted": order.sender_hash is not None,
        "receiving_available": receiver is not None if order.receiver_id else bool(providers),
    }


@router.get("/{public_id}")
async def get_checkout(public_id: UUID, db: DB) -> dict[str, object]:
    return await checkout_view(db, await find_order(db, public_id))


@router.post("/{public_id}/sessions", status_code=201)
async def create_session(public_id: UUID, db: DB) -> dict[str, object]:
    order = await find_order(db, public_id)
    if visible_status(order) in TERMINAL:
        raise HTTPException(409, "ORDER_UNAVAILABLE")
    token = secrets.token_urlsafe(32)
    db.add(
        CheckoutSession(
            organization_id=order.organization_id,
            order_id=order.id,
            token_hash=digest(token),
            expires_at=order.expires_at,
        )
    )
    await db.commit()
    return {"token": token, "expires_at": order.expires_at}


@router.post("/{public_id}/sender")
async def submit_sender(
    public_id: UUID,
    data: SenderInput,
    db: DB,
    x_checkout_session: Annotated[str, Header(min_length=32, max_length=128)],
) -> dict[str, object]:
    order = await find_order(db, public_id, lock=True)
    session = await db.scalar(
        select(CheckoutSession).where(
            CheckoutSession.order_id == order.id,
            CheckoutSession.organization_id == order.organization_id,
            CheckoutSession.token_hash == digest(x_checkout_session),
            CheckoutSession.expires_at > now(),
        )
    )
    if session is None:
        raise HTTPException(401, "CHECKOUT_SESSION_INVALID")
    if visible_status(order) in TERMINAL:
        raise HTTPException(409, "ORDER_UNAVAILABLE")
    if order.preferred_provider and order.preferred_provider != data.provider:
        raise HTTPException(409, "INVALID_PROVIDER")
    sender_hash = phone_fingerprint(data.sender)
    if order.sender_hash:
        if order.sender_hash != sender_hash:
            raise HTTPException(409, "CHECKOUT_ALREADY_STARTED")
        return await checkout_view(db, order)
    if order.status != "CREATED":
        raise HTTPException(409, "ORDER_STATE_CONFLICT")
    app = await db.get(Application, order.application_id)
    assert app is not None
    candidates = await db.scalars(
        select(ReceiverAccount)
        .where(
            ReceiverAccount.organization_id == order.organization_id,
            ReceiverAccount.environment == app.environment,
            ReceiverAccount.provider == data.provider,
            ReceiverAccount.status == "ACTIVE",
            healthy_device(),
        )
        .order_by(ReceiverAccount.priority.desc(), ReceiverAccount.created_at, ReceiverAccount.id)
        .with_for_update(skip_locked=True)
    )
    selected = None
    for candidate in candidates:
        if candidate.soft_daily_limit_minor:
            day_start = now().replace(hour=0, minute=0, second=0, microsecond=0)
            used = await db.scalar(
                select(func.coalesce(func.sum(Order.amount_minor), 0)).where(
                    Order.organization_id == order.organization_id,
                    Order.receiver_id == candidate.id,
                    Order.created_at >= day_start,
                    or_(
                        Order.status == "CONFIRMED",
                        (Order.status.not_in(TERMINAL)) & (Order.expires_at > now()),
                    ),
                )
            )
            if (used or 0) + order.amount_minor > candidate.soft_daily_limit_minor:
                continue
        selected = candidate
        break
    if selected is None:
        raise HTTPException(409, "NO_HEALTHY_RECEIVER")
    order.receiver_id = selected.id
    order.preferred_provider = data.provider
    order.sender_encrypted = encrypt(data.sender)
    order.sender_hash = sender_hash
    transition(order, "AWAITING_PAYMENT")
    db.add(
        AuditLog(
            organization_id=order.organization_id, action="checkout.started", resource_id=order.id
        )
    )
    await db.commit()
    return await checkout_view(db, order)


async def status_events(public_id: UUID) -> AsyncIterator[str]:
    # ponytail: short DB polling; use PostgreSQL notifications when concurrent checkouts grow.
    previous = None
    for _ in range(12):
        async with session_factory() as db:
            order = await find_order(db, public_id)
            status = visible_status(order)
        if status != previous:
            yield f"event: status\ndata: {json.dumps({'status': status})}\n\n"
            previous = status
        else:
            yield ": heartbeat\n\n"
        if status in TERMINAL:
            return
        await asyncio.sleep(2)


@router.get("/{public_id}/events")
async def events(public_id: UUID, db: DB) -> StreamingResponse:
    await find_order(db, public_id)
    await db.rollback()  # Do not hold a connection while waiting on an SSE client.
    return StreamingResponse(
        status_events(public_id),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )
