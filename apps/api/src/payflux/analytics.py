"""Tenant-scoped operational analytics and bounded finance exports."""

import csv
import io
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from starlette.responses import StreamingResponse

from payflux.auth import DB, Actor
from payflux.config import settings
from payflux.models import (
    Application,
    Device,
    DeviceHeartbeat,
    DeviceReceiver,
    IncomingTransaction,
    Order,
    Payment,
    ReceiverAccount,
    ReconciliationCase,
    WebhookDelivery,
    WebhookEndpoint,
    now,
)
from payflux.permissions import require_capability
from payflux.tenancy import membership

router = APIRouter(prefix="/api/v1/organizations/{organization_id}/analytics", tags=["Analytics"])


def date_range(start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
    end = end or now()
    start = start or end - timedelta(days=30)
    if start.utcoffset() is None or end.utcoffset() is None or start >= end:
        raise HTTPException(422, "INVALID_DATE_RANGE")
    if end - start > timedelta(days=366):
        raise HTTPException(422, "DATE_RANGE_TOO_LARGE")
    return start, end


def heartbeat_coverage(
    devices: list[Device],
    heartbeats: list[DeviceHeartbeat],
    start: datetime,
    end: datetime,
) -> float:
    covered = 0.0
    by_device = {
        device.id: sorted(
            (heartbeat for heartbeat in heartbeats if heartbeat.device_id == device.id),
            key=lambda heartbeat: heartbeat.created_at,
        )
        for device in devices
    }
    for device in devices:
        device_start = max(start, device.created_at)
        device_end = min(end, device.revoked_at or end)
        cursor = device_start
        for heartbeat in by_device[device.id]:
            interval_start = max(device_start, heartbeat.created_at)
            interval_end = min(
                device_end,
                heartbeat.created_at + timedelta(seconds=settings.device_online_seconds),
            )
            if interval_end > max(cursor, interval_start):
                covered += (interval_end - max(cursor, interval_start)).total_seconds()
                cursor = interval_end
    return covered


@router.get("")
async def analytics(
    organization_id: UUID,
    user: Actor,
    db: DB,
    environment: Literal["test", "live"] = "test",
    from_at: Annotated[datetime | None, Query(alias="from")] = None,
    to_at: Annotated[datetime | None, Query(alias="to")] = None,
) -> dict[str, object]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "analytics.read")
    start, end = date_range(from_at, to_at)
    app_ids = select(Application.id).where(
        Application.organization_id == organization_id,
        Application.environment == environment,
    )
    order_count = await db.scalar(
        select(func.count(Order.id)).where(
            Order.organization_id == organization_id,
            Order.application_id.in_(app_ids),
            Order.created_at >= start,
            Order.created_at < end,
        )
    )
    confirmed_amount, confirmed_count, average_seconds = (
        await db.execute(
            select(
                func.coalesce(func.sum(Payment.amount_minor), 0),
                func.count(Payment.id),
                func.avg(func.extract("epoch", Payment.confirmed_at - Order.created_at)),
            )
            .join(Order, Order.id == Payment.order_id)
            .where(
                Payment.organization_id == organization_id,
                Payment.application_id.in_(app_ids),
                Payment.status == "CONFIRMED",
                Payment.confirmed_at >= start,
                Payment.confirmed_at < end,
            )
        )
    ).one()
    converted_orders = await db.scalar(
        select(func.count(Payment.id))
        .join(Order, Order.id == Payment.order_id)
        .where(
            Payment.organization_id == organization_id,
            Payment.application_id.in_(app_ids),
            Payment.status == "CONFIRMED",
            Order.created_at >= start,
            Order.created_at < end,
            Payment.confirmed_at < end,
        )
    )
    case_count, manual_reviews = (
        await db.execute(
            select(
                func.count(ReconciliationCase.id),
                func.count(ReconciliationCase.id).filter(
                    ReconciliationCase.decision == "MANUAL_REVIEW"
                ),
            ).where(
                ReconciliationCase.organization_id == organization_id,
                ReconciliationCase.application_id.in_(app_ids),
                ReconciliationCase.created_at >= start,
                ReconciliationCase.created_at < end,
            )
        )
    ).one()
    unmatched_amount = await db.scalar(
        select(func.coalesce(func.sum(IncomingTransaction.amount_minor), 0))
        .join(ReconciliationCase, ReconciliationCase.transaction_id == IncomingTransaction.id)
        .where(
            IncomingTransaction.organization_id == organization_id,
            IncomingTransaction.environment == environment,
            ReconciliationCase.decision == "NO_MATCH",
            IncomingTransaction.created_at >= start,
            IncomingTransaction.created_at < end,
        )
    )
    providers = await db.execute(
        select(Payment.provider, func.sum(Payment.amount_minor), func.count(Payment.id))
        .where(
            Payment.organization_id == organization_id,
            Payment.application_id.in_(app_ids),
            Payment.status == "CONFIRMED",
            Payment.confirmed_at >= start,
            Payment.confirmed_at < end,
        )
        .group_by(Payment.provider)
        .order_by(Payment.provider)
    )
    receivers = await db.execute(
        select(
            IncomingTransaction.receiver_id, func.sum(Payment.amount_minor), func.count(Payment.id)
        )
        .join(IncomingTransaction, IncomingTransaction.id == Payment.transaction_id)
        .where(
            Payment.organization_id == organization_id,
            Payment.application_id.in_(app_ids),
            Payment.status == "CONFIRMED",
            Payment.confirmed_at >= start,
            Payment.confirmed_at < end,
        )
        .group_by(IncomingTransaction.receiver_id)
        .order_by(IncomingTransaction.receiver_id)
    )
    delivery_counts = {
        status: count
        for status, count in await db.execute(
            select(WebhookDelivery.status, func.count(WebhookDelivery.id))
            .join(WebhookEndpoint, WebhookEndpoint.id == WebhookDelivery.endpoint_id)
            .where(
                WebhookEndpoint.organization_id == organization_id,
                WebhookEndpoint.application_id.in_(app_ids),
                WebhookDelivery.created_at >= start,
                WebhookDelivery.created_at < end,
            )
            .group_by(WebhookDelivery.status)
        )
    }
    devices = list(
        await db.scalars(
            select(Device)
            .join(DeviceReceiver, DeviceReceiver.device_id == Device.id)
            .join(ReceiverAccount, ReceiverAccount.id == DeviceReceiver.receiver_id)
            .where(
                Device.organization_id == organization_id,
                Device.platform != "SIMULATOR",
                ReceiverAccount.environment == environment,
            )
            .distinct()
        )
    )
    heartbeats = list(
        await db.scalars(
            select(DeviceHeartbeat).where(
                DeviceHeartbeat.organization_id == organization_id,
                DeviceHeartbeat.device_id.in_([device.id for device in devices]),
                DeviceHeartbeat.background_ready.is_(True),
                DeviceHeartbeat.created_at
                >= start - timedelta(seconds=settings.device_online_seconds),
                DeviceHeartbeat.created_at < end,
            )
        )
    )
    eligible_seconds = sum(
        max(
            0.0,
            (min(end, device.revoked_at or end) - max(start, device.created_at)).total_seconds(),
        )
        for device in devices
    )
    online_seconds = heartbeat_coverage(devices, heartbeats, start, end)
    attempted_deliveries = sum(delivery_counts.values())
    return {
        "environment": environment,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "confirmed_amount_minor": int(confirmed_amount),
        "confirmed_payments": confirmed_count,
        "confirmation_rate": (converted_orders or 0) / order_count if order_count else 0,
        "manual_review_rate": manual_reviews / case_count if case_count else 0,
        "unmatched_amount_minor": int(unmatched_amount or 0),
        "average_confirmation_seconds": round(float(average_seconds or 0), 3),
        "provider_distribution": [
            {"provider": provider, "amount_minor": int(amount), "count": count}
            for provider, amount, count in providers
        ],
        "receiver_distribution": [
            {"receiver_id": str(receiver_id), "amount_minor": int(amount), "count": count}
            for receiver_id, amount, count in receivers
        ],
        "webhook_success_rate": (
            delivery_counts.get("SUCCEEDED", 0) / attempted_deliveries
            if attempted_deliveries
            else 0
        ),
        "device_uptime_rate": min(1.0, online_seconds / eligible_seconds)
        if eligible_seconds
        else 0,
    }


@router.get("/payments.csv")
async def payment_export(
    organization_id: UUID,
    user: Actor,
    db: DB,
    environment: Literal["test", "live"] = "test",
    from_at: Annotated[datetime | None, Query(alias="from")] = None,
    to_at: Annotated[datetime | None, Query(alias="to")] = None,
) -> StreamingResponse:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "analytics.read")
    start, end = date_range(from_at, to_at)
    app_ids = select(Application.id).where(
        Application.organization_id == organization_id,
        Application.environment == environment,
    )
    rows = await db.execute(
        select(Payment)
        .where(
            Payment.organization_id == organization_id,
            Payment.application_id.in_(app_ids),
            Payment.confirmed_at >= start,
            Payment.confirmed_at < end,
        )
        .order_by(Payment.confirmed_at, Payment.id)
        .limit(10000)
    )
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "payment_id",
            "application_id",
            "order_id",
            "transaction_id",
            "provider",
            "amount_minor",
            "currency",
            "status",
            "confirmed_at",
        ]
    )
    for (payment,) in rows:
        writer.writerow(
            [
                payment.id,
                payment.application_id,
                payment.order_id or "",
                payment.transaction_id,
                payment.provider,
                payment.amount_minor,
                payment.currency,
                payment.status,
                payment.confirmed_at.isoformat(),
            ]
        )
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="payflux-payments.csv"'},
    )
