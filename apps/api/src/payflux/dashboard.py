from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import func, select

from payflux.auth import DB, Actor
from payflux.config import settings
from payflux.models import (
    Application,
    AuditLog,
    Device,
    IncomingTransaction,
    Order,
    OutboxEvent,
    Payment,
    ReconciliationCase,
    WebhookDelivery,
    WebhookEndpoint,
    now,
)
from payflux.permissions import require_capability
from payflux.tenancy import membership
from payflux.transactions import transaction_output

router = APIRouter(prefix="/api/v1/organizations/{organization_id}", tags=["Dashboard"])
OPEN_ORDERS = {"CREATED", "AWAITING_PAYMENT", "CANDIDATE_FOUND", "VERIFYING", "MANUAL_REVIEW"}


@router.get("/dashboard")
async def dashboard(
    organization_id: UUID,
    user: Actor,
    db: DB,
    environment: Literal["test", "live"] = "test",
) -> dict[str, object]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "analytics.read")
    app_ids = select(Application.id).where(
        Application.organization_id == organization_id,
        Application.environment == environment,
    )
    confirmed_amount, confirmed_count = (
        await db.execute(
            select(func.coalesce(func.sum(Payment.amount_minor), 0), func.count(Payment.id)).where(
                Payment.organization_id == organization_id,
                Payment.application_id.in_(app_ids),
                Payment.status == "CONFIRMED",
            )
        )
    ).one()
    pending = await db.scalar(
        select(func.count(Order.id)).where(
            Order.organization_id == organization_id,
            Order.application_id.in_(app_ids),
            Order.status.in_(OPEN_ORDERS),
            Order.expires_at > now(),
        )
    )
    review = await db.scalar(
        select(func.count(ReconciliationCase.id))
        .join(IncomingTransaction, IncomingTransaction.id == ReconciliationCase.transaction_id)
        .where(
            ReconciliationCase.organization_id == organization_id,
            ReconciliationCase.status == "OPEN",
            IncomingTransaction.environment == environment,
        )
    )
    unmatched = await db.scalar(
        select(func.coalesce(func.sum(IncomingTransaction.amount_minor), 0))
        .join(ReconciliationCase, ReconciliationCase.transaction_id == IncomingTransaction.id)
        .where(
            IncomingTransaction.organization_id == organization_id,
            IncomingTransaction.environment == environment,
            ReconciliationCase.status == "OPEN",
            ReconciliationCase.decision == "NO_MATCH",
        )
    )
    providers = await db.execute(
        select(Payment.provider, func.sum(Payment.amount_minor), func.count(Payment.id))
        .where(
            Payment.organization_id == organization_id,
            Payment.application_id.in_(app_ids),
            Payment.status == "CONFIRMED",
        )
        .group_by(Payment.provider)
        .order_by(Payment.provider)
    )
    since = (now() - timedelta(days=6)).date()
    daily_rows = await db.execute(
        select(func.date(Payment.confirmed_at), func.sum(Payment.amount_minor))
        .where(
            Payment.organization_id == organization_id,
            Payment.application_id.in_(app_ids),
            Payment.status == "CONFIRMED",
            Payment.confirmed_at >= now() - timedelta(days=7),
        )
        .group_by(func.date(Payment.confirmed_at))
    )
    daily = {str(day): int(amount) for day, amount in daily_rows}
    recent = list(
        await db.scalars(
            select(IncomingTransaction)
            .where(
                IncomingTransaction.organization_id == organization_id,
                IncomingTransaction.environment == environment,
            )
            .order_by(IncomingTransaction.created_at.desc(), IncomingTransaction.id)
            .limit(8)
        )
    )
    devices = list(
        await db.scalars(
            select(Device)
            .where(Device.organization_id == organization_id)
            .order_by(Device.created_at.desc())
            .limit(100)
        )
    )
    online_after = now() - timedelta(seconds=settings.device_online_seconds)
    delivery_counts: dict[str, int] = {
        status: count
        for status, count in await db.execute(
            select(WebhookDelivery.status, func.count(WebhookDelivery.id))
            .join(WebhookEndpoint, WebhookEndpoint.id == WebhookDelivery.endpoint_id)
            .where(
                WebhookEndpoint.organization_id == organization_id,
                WebhookEndpoint.application_id.in_(app_ids),
            )
            .group_by(WebhookDelivery.status)
        )
    }
    latest_payment = await db.scalar(
        select(Payment)
        .where(
            Payment.organization_id == organization_id,
            Payment.application_id.in_(app_ids),
        )
        .order_by(Payment.confirmed_at.desc(), Payment.id)
        .limit(1)
    )
    payment_timeline = None
    if latest_payment:
        stages: list[dict[str, str]] = []
        order = await db.get(Order, latest_payment.order_id) if latest_payment.order_id else None
        transaction = await db.get(IncomingTransaction, latest_payment.transaction_id)
        if order:
            stages.append({"stage": "Order created", "at": order.created_at.isoformat()})
            checkout_at = await db.scalar(
                select(AuditLog.created_at)
                .where(
                    AuditLog.organization_id == organization_id,
                    AuditLog.resource_id == order.id,
                    AuditLog.action == "checkout.started",
                )
                .order_by(AuditLog.created_at)
                .limit(1)
            )
            if checkout_at:
                stages.append({"stage": "Checkout started", "at": checkout_at.isoformat()})
        if transaction:
            stages.append(
                {"stage": "Transaction detected", "at": transaction.created_at.isoformat()}
            )
        case = await db.scalar(
            select(ReconciliationCase).where(
                ReconciliationCase.transaction_id == latest_payment.transaction_id
            )
        )
        if case:
            stages.append(
                {
                    "stage": "Match candidate" if case.decision == "AUTO_MATCH" else "Reviewed",
                    "at": case.created_at.isoformat(),
                }
            )
        stages.append({"stage": "Payment confirmed", "at": latest_payment.confirmed_at.isoformat()})
        webhook_event = await db.scalar(
            select(OutboxEvent)
            .where(
                OutboxEvent.organization_id == organization_id,
                OutboxEvent.aggregate_type == "payment",
                OutboxEvent.aggregate_id == latest_payment.id,
                OutboxEvent.event_type == "payment.confirmed",
            )
            .order_by(OutboxEvent.created_at)
            .limit(1)
        )
        if webhook_event:
            stages.append({"stage": "Webhook created", "at": webhook_event.created_at.isoformat()})
            delivered_at = await db.scalar(
                select(WebhookDelivery.delivered_at)
                .where(
                    WebhookDelivery.outbox_event_id == webhook_event.id,
                    WebhookDelivery.status == "SUCCEEDED",
                )
                .order_by(WebhookDelivery.delivered_at)
                .limit(1)
            )
            if delivered_at:
                stages.append({"stage": "Webhook delivered", "at": delivered_at.isoformat()})
        payment_timeline = {
            "id": str(latest_payment.id),
            "provider": latest_payment.provider,
            "amount_minor": latest_payment.amount_minor,
            "status": latest_payment.status,
            "stages": sorted(stages, key=lambda stage: stage["at"]),
        }
    return {
        "environment": environment,
        "confirmed_amount_minor": int(confirmed_amount),
        "confirmed_payments": confirmed_count,
        "pending_orders": pending or 0,
        "review_cases": review or 0,
        "unmatched_amount_minor": int(unmatched or 0),
        "provider_split": [
            {"provider": provider, "amount_minor": int(amount), "count": count}
            for provider, amount, count in providers
        ],
        "daily_volume": [
            {
                "date": str(since + timedelta(days=index)),
                "amount_minor": daily.get(str(since + timedelta(days=index)), 0),
            }
            for index in range(7)
        ],
        "recent_transactions": [transaction_output(row).model_dump(mode="json") for row in recent],
        "devices": [
            {
                "id": str(device.id),
                "label": device.label,
                "model": device.model,
                "status": device.status,
                "last_seen_at": device.last_seen_at.isoformat() if device.last_seen_at else None,
                "online": bool(
                    device.status == "ACTIVE"
                    and device.background_ready
                    and device.last_seen_at
                    and device.last_seen_at >= online_after
                ),
                "queue_depth": device.queue_depth,
                "parser_version": device.parser_version,
            }
            for device in devices
        ],
        "webhooks": {
            "succeeded": delivery_counts.get("SUCCEEDED", 0),
            "failed": delivery_counts.get("FAILED", 0),
        },
        "latest_payment": payment_timeline,
    }
