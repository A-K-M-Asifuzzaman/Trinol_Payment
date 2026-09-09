import asyncio
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import time
from datetime import datetime
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from payflux.auth import DB, Actor
from payflux.models import AuditLog, OutboxEvent, WebhookDelivery, WebhookEndpoint, now
from payflux.permissions import require_capability
from payflux.privacy import decrypt, encrypt
from payflux.schemas import Input
from payflux.tenancy import application, membership

router = APIRouter(
    prefix="/api/v1/organizations/{organization_id}/applications/{application_id}/webhooks",
    tags=["Webhooks"],
)
EVENTS = frozenset(
    {
        "order.created",
        "order.awaiting_payment",
        "transaction.detected",
        "payment.confirmed",
        "payment.manual_review",
        "transaction.unmatched",
        "order.expired",
        "device.offline",
        "device.recovered",
        "payment.reversed",
    }
)


def webhook_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Webhook URL must be an HTTPS URL without credentials")
    if parsed.fragment or len(value) > 2048:
        raise ValueError("Webhook URL is invalid")
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        return value
    if not address.is_global:
        raise ValueError("Webhook URL must use a public address")
    return value


class WebhookInput(Input):
    url: str = Field(min_length=1, max_length=2048)
    subscribed_events: set[str] = Field(min_length=1, max_length=len(EVENTS))

    @field_validator("url")
    @classmethod
    def valid_url(cls, value: str) -> str:
        return webhook_url(value)

    @field_validator("subscribed_events")
    @classmethod
    def valid_events(cls, value: set[str]) -> set[str]:
        if not value <= EVENTS:
            raise ValueError("Unsupported webhook event")
        return value


class WebhookOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    url: str
    subscribed_events: list[str]
    enabled: bool
    created_at: datetime
    rotated_at: datetime | None


class WebhookCreated(WebhookOutput):
    secret: str


async def persist_webhook(
    db: DB,
    organization_id: UUID,
    application_id: UUID,
    data: WebhookInput,
    actor_id: UUID | None,
) -> WebhookCreated:
    secret = "whsec_" + secrets.token_urlsafe(32)
    endpoint = WebhookEndpoint(
        organization_id=organization_id,
        application_id=application_id,
        url=data.url,
        subscribed_events=sorted(data.subscribed_events),
        secret_encrypted=encrypt(secret),
    )
    db.add(endpoint)
    await db.flush()
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=actor_id,
            action="webhook.created",
            resource_id=endpoint.id,
        )
    )
    await db.commit()
    return WebhookCreated(**WebhookOutput.model_validate(endpoint).model_dump(), secret=secret)


class DeliveryOutput(BaseModel):
    id: UUID
    delivery_id: UUID
    event_id: str
    event_type: str
    attempt_number: int
    status: str
    response_status: int | None
    error_code: str | None
    duration_ms: int
    created_at: datetime
    delivered_at: datetime | None


async def endpoint_scope(
    db: AsyncSession, organization_id: UUID, application_id: UUID, endpoint_id: UUID
) -> WebhookEndpoint:
    endpoint = await db.scalar(
        select(WebhookEndpoint).where(
            WebhookEndpoint.id == endpoint_id,
            WebhookEndpoint.organization_id == organization_id,
            WebhookEndpoint.application_id == application_id,
        )
    )
    if endpoint is None:
        raise HTTPException(404, "WEBHOOK_NOT_FOUND")
    return endpoint


@router.post("", response_model=WebhookCreated, status_code=201)
async def create_webhook(
    organization_id: UUID, application_id: UUID, data: WebhookInput, user: Actor, db: DB
) -> WebhookCreated:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "webhooks.manage")
    await application(db, member, application_id)
    return await persist_webhook(db, organization_id, application_id, data, user.id)


@router.get("", response_model=list[WebhookOutput])
async def list_webhooks(
    organization_id: UUID, application_id: UUID, user: Actor, db: DB
) -> list[WebhookEndpoint]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "webhooks.manage")
    await application(db, member, application_id)
    return list(
        await db.scalars(
            select(WebhookEndpoint)
            .where(
                WebhookEndpoint.organization_id == organization_id,
                WebhookEndpoint.application_id == application_id,
            )
            .order_by(WebhookEndpoint.created_at.desc(), WebhookEndpoint.id)
        )
    )


@router.post("/{endpoint_id}/rotate", response_model=WebhookCreated)
async def rotate_webhook(
    organization_id: UUID, application_id: UUID, endpoint_id: UUID, user: Actor, db: DB
) -> WebhookCreated:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "webhooks.manage")
    await application(db, member, application_id)
    endpoint = await endpoint_scope(db, organization_id, application_id, endpoint_id)
    secret = "whsec_" + secrets.token_urlsafe(32)
    endpoint.secret_encrypted = encrypt(secret)
    endpoint.rotated_at = now()
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action="webhook.secret_rotated",
            resource_id=endpoint.id,
        )
    )
    await db.commit()
    return WebhookCreated(**WebhookOutput.model_validate(endpoint).model_dump(), secret=secret)


@router.post("/{endpoint_id}/disable", status_code=204)
async def disable_webhook(
    organization_id: UUID, application_id: UUID, endpoint_id: UUID, user: Actor, db: DB
) -> None:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "webhooks.manage")
    await application(db, member, application_id)
    endpoint = await endpoint_scope(db, organization_id, application_id, endpoint_id)
    if endpoint.enabled:
        endpoint.enabled = False
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor_id=user.id,
                action="webhook.disabled",
                resource_id=endpoint.id,
            )
        )
    await db.commit()


@router.get("/{endpoint_id}/deliveries", response_model=list[DeliveryOutput])
async def list_deliveries(
    organization_id: UUID,
    application_id: UUID,
    endpoint_id: UUID,
    user: Actor,
    db: DB,
    limit: int = Query(default=50, ge=1, le=100),
) -> list[DeliveryOutput]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "webhooks.manage")
    await application(db, member, application_id)
    await endpoint_scope(db, organization_id, application_id, endpoint_id)
    rows = await db.execute(
        select(WebhookDelivery, OutboxEvent)
        .join(OutboxEvent, OutboxEvent.id == WebhookDelivery.outbox_event_id)
        .where(WebhookDelivery.endpoint_id == endpoint_id)
        .order_by(WebhookDelivery.created_at.desc(), WebhookDelivery.id)
        .limit(limit)
    )
    return [
        DeliveryOutput(
            id=delivery.id,
            delivery_id=delivery.delivery_id,
            event_id=str(event.payload.get("event_id", event.id)),
            event_type=event.event_type,
            attempt_number=delivery.attempt_number,
            status=delivery.status,
            response_status=delivery.response_status,
            error_code=delivery.error_code,
            duration_ms=delivery.duration_ms,
            created_at=delivery.created_at,
            delivered_at=delivery.delivered_at,
        )
        for delivery, event in rows
    ]


@router.post("/{endpoint_id}/deliveries/{delivery_id}/redeliver", status_code=202)
async def redeliver(
    organization_id: UUID,
    application_id: UUID,
    endpoint_id: UUID,
    delivery_id: UUID,
    user: Actor,
    db: DB,
) -> dict[str, UUID]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "webhooks.manage")
    await application(db, member, application_id)
    endpoint = await endpoint_scope(db, organization_id, application_id, endpoint_id)
    delivery = await db.scalar(
        select(WebhookDelivery).where(
            WebhookDelivery.id == delivery_id,
            WebhookDelivery.endpoint_id == endpoint.id,
        )
    )
    if delivery is None:
        raise HTTPException(404, "DELIVERY_NOT_FOUND")
    original = await db.get(OutboxEvent, delivery.outbox_event_id)
    assert original
    queued = OutboxEvent(
        organization_id=organization_id,
        application_id=application_id,
        event_type=original.event_type,
        aggregate_type=original.aggregate_type,
        aggregate_id=original.aggregate_id,
        payload=original.payload,
        target_endpoint_id=endpoint.id,
    )
    db.add(queued)
    await db.flush()
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action="webhook.redelivery_queued",
            resource_id=queued.id,
        )
    )
    await db.commit()
    return {"outbox_event_id": queued.id}


def normalized_body(event: OutboxEvent) -> bytes:
    payload = {
        **event.payload,
        "event_id": str(event.payload.get("event_id", event.id)),
        "event_type": event.event_type,
        "event_version": str(event.payload.get("event_version", "1")),
        "api_version": str(event.payload.get("api_version", "v1")),
        "occurred_at": str(event.payload.get("occurred_at", event.created_at.isoformat())),
        "organization_id": str(event.organization_id),
        "application_id": str(event.application_id),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


async def public_destination(url: str) -> None:
    host = urlsplit(webhook_url(url)).hostname
    assert host
    records = await asyncio.to_thread(socket.getaddrinfo, host, 443, type=socket.SOCK_STREAM)
    if not records or any(not ipaddress.ip_address(record[4][0]).is_global for record in records):
        raise RuntimeError("WEBHOOK_DESTINATION_BLOCKED")


async def deliver_event(
    db: AsyncSession, event: OutboxEvent, client: httpx.AsyncClient | None = None
) -> None:
    query = select(WebhookEndpoint).where(
        WebhookEndpoint.organization_id == event.organization_id,
        WebhookEndpoint.application_id == event.application_id,
        WebhookEndpoint.enabled.is_(True),
        WebhookEndpoint.subscribed_events.contains([event.event_type]),
    )
    if event.target_endpoint_id:
        query = query.where(WebhookEndpoint.id == event.target_endpoint_id)
    endpoints = list(await db.scalars(query.order_by(WebhookEndpoint.id)))
    body = normalized_body(event)
    failed = False
    own_client = client is None
    sender = client or httpx.AsyncClient(timeout=10, follow_redirects=False)
    try:
        for endpoint in endpoints:
            succeeded = await db.scalar(
                select(WebhookDelivery.id).where(
                    WebhookDelivery.endpoint_id == endpoint.id,
                    WebhookDelivery.outbox_event_id == event.id,
                    WebhookDelivery.status == "SUCCEEDED",
                )
            )
            if succeeded:
                continue
            attempt = (
                await db.scalar(
                    select(func.coalesce(func.max(WebhookDelivery.attempt_number), 0)).where(
                        WebhookDelivery.endpoint_id == endpoint.id,
                        WebhookDelivery.outbox_event_id == event.id,
                    )
                )
                or 0
            ) + 1
            delivery_id = uuid4()
            timestamp = str(int(time.time()))
            signature = hmac.new(
                decrypt(endpoint.secret_encrypted).encode(),
                timestamp.encode() + b"." + body,
                hashlib.sha256,
            ).hexdigest()
            started = time.monotonic()
            response_status = None
            error_code = None
            try:
                if own_client:
                    await public_destination(endpoint.url)
                response = await sender.post(
                    endpoint.url,
                    content=body,
                    headers={
                        "Content-Type": "application/json",
                        "PayFlux-Event": event.event_type,
                        "PayFlux-Delivery-ID": str(delivery_id),
                        "PayFlux-Timestamp": timestamp,
                        "PayFlux-Signature": f"v1={signature}",
                    },
                )
                response_status = response.status_code
                success = 200 <= response.status_code < 300
                if not success:
                    error_code = "HTTP_ERROR"
            except (httpx.HTTPError, OSError, RuntimeError):
                success, error_code = False, "DELIVERY_ERROR"
            duration_ms = max(0, round((time.monotonic() - started) * 1000))
            db.add(
                WebhookDelivery(
                    endpoint_id=endpoint.id,
                    outbox_event_id=event.id,
                    delivery_id=delivery_id,
                    attempt_number=attempt,
                    status="SUCCEEDED" if success else "FAILED",
                    response_status=response_status,
                    error_code=error_code,
                    duration_ms=duration_ms,
                    delivered_at=now() if success else None,
                )
            )
            failed = failed or not success
        await db.commit()
    finally:
        if own_client:
            await sender.aclose()
    if failed:
        raise RuntimeError("WEBHOOK_DELIVERY_FAILED")
