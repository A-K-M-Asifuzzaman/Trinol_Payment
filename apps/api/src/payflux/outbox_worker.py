"""PostgreSQL-backed maintenance and outbox worker primitives."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from payflux.config import settings
from payflux.db import session_factory
from payflux.models import (
    Application,
    AuditLog,
    Device,
    LedgerEntry,
    Order,
    OutboxEvent,
    TransactionObservation,
    now,
)

Handler = Callable[[AsyncSession, OutboxEvent], Awaitable[None]]
TERMINAL_ORDERS = {"CONFIRMED", "CANCELLED", "EXPIRED", "FAILED"}
RETRY_SECONDS = (30, 120, 600, 1800, 7200, 28800, 86400)


async def redact_observations(db: AsyncSession, limit: int = 100) -> int:
    observation_ids = list(
        await db.scalars(
            select(TransactionObservation.id)
            .where(
                TransactionObservation.normalized_encrypted.is_not(None),
                TransactionObservation.created_at
                < now() - timedelta(days=settings.sensitive_retention_days),
            )
            .order_by(TransactionObservation.created_at, TransactionObservation.id)
            .limit(limit)
        )
    )
    if observation_ids:
        await db.execute(
            update(TransactionObservation)
            .where(TransactionObservation.id.in_(observation_ids))
            .values(normalized_encrypted=None)
        )
    await db.commit()
    return len(observation_ids)


async def expire_orders(db: AsyncSession, limit: int = 100) -> int:
    orders = list(
        await db.scalars(
            select(Order)
            .where(Order.status.not_in(TERMINAL_ORDERS), Order.expires_at <= now())
            .order_by(Order.expires_at, Order.id)
            .with_for_update(skip_locked=True)
            .limit(limit)
        )
    )
    for order in orders:
        order.status = "EXPIRED"
        event_id = uuid4()
        db.add_all(
            [
                LedgerEntry(
                    organization_id=order.organization_id,
                    order_id=order.id,
                    entry_type="ORDER_EXPIRED",
                    payload={},
                ),
                OutboxEvent(
                    id=event_id,
                    organization_id=order.organization_id,
                    application_id=order.application_id,
                    event_type="order.expired",
                    aggregate_type="order",
                    aggregate_id=order.id,
                    payload={"event_id": str(event_id), "order_id": str(order.id)},
                ),
                AuditLog(
                    organization_id=order.organization_id,
                    action="order.expired",
                    resource_id=order.id,
                ),
            ]
        )
    await db.commit()
    return len(orders)


async def mark_offline_devices(db: AsyncSession, limit: int = 100) -> int:
    threshold = now() - timedelta(seconds=settings.device_online_seconds)
    devices = list(
        await db.scalars(
            select(Device)
            .where(
                Device.status == "ACTIVE",
                Device.platform != "SIMULATOR",
                Device.last_seen_at.is_not(None),
                Device.last_seen_at < threshold,
                Device.offline_notified_at.is_(None),
            )
            .order_by(Device.last_seen_at, Device.id)
            .with_for_update(skip_locked=True)
            .limit(limit)
        )
    )
    for device in devices:
        device.offline_notified_at = now()
        applications = await db.scalars(
            select(Application.id).where(Application.organization_id == device.organization_id)
        )
        for application_id in applications:
            event_id = uuid4()
            db.add(
                OutboxEvent(
                    id=event_id,
                    organization_id=device.organization_id,
                    application_id=application_id,
                    event_type="device.offline",
                    aggregate_type="device",
                    aggregate_id=device.id,
                    payload={"event_id": str(event_id), "device_id": str(device.id)},
                )
            )
    await db.commit()
    return len(devices)


async def claim_event(db: AsyncSession, lease_seconds: int = 60) -> tuple[UUID, UUID] | None:
    stale = now() - timedelta(seconds=lease_seconds)
    event = await db.scalar(
        select(OutboxEvent)
        .where(
            OutboxEvent.finished_at.is_(None),
            OutboxEvent.available_at <= now(),
            or_(
                OutboxEvent.status == "PENDING",
                (OutboxEvent.status == "PROCESSING") & (OutboxEvent.locked_at < stale),
            ),
        )
        .order_by(OutboxEvent.available_at, OutboxEvent.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if event is None:
        return None
    event.status = "PROCESSING"
    event.locked_at = now()
    event.lock_token = uuid4()
    event.attempts += 1
    await db.commit()
    return event.id, event.lock_token


async def finish_event(db: AsyncSession, event_id: UUID, lock_token: UUID, succeeded: bool) -> None:
    event = await db.scalar(
        select(OutboxEvent)
        .where(OutboxEvent.id == event_id, OutboxEvent.lock_token == lock_token)
        .with_for_update()
    )
    if event is None or event.status != "PROCESSING":
        return
    event.locked_at = None
    event.lock_token = None
    if succeeded:
        event.status, event.finished_at = "PROCESSED", now()
    elif event.attempts > len(RETRY_SECONDS):
        event.status, event.finished_at = "DEAD", now()
    else:
        event.status = "PENDING"
        event.available_at = now() + timedelta(seconds=RETRY_SECONDS[event.attempts - 1])
    await db.commit()


async def process_one(factory: async_sessionmaker[AsyncSession], handler: Handler) -> bool:
    async with factory() as db:
        claim = await claim_event(db)
    if claim is None:
        return False
    event_id, lock_token = claim
    succeeded = False
    try:
        async with factory() as db:
            event = await db.get(OutboxEvent, event_id)
            assert event
            await handler(db, event)
            succeeded = True
    finally:
        async with factory() as db:
            await finish_event(db, event_id, lock_token, succeeded)
    return True


async def main() -> None:
    from payflux.webhooks import deliver_event

    while True:
        async with session_factory() as db:
            expired = await expire_orders(db)
        async with session_factory() as db:
            offline = await mark_offline_devices(db)
        async with session_factory() as db:
            redacted = await redact_observations(db)
        try:
            delivered = await process_one(session_factory, deliver_event)
        except RuntimeError:
            delivered = True
        if not expired and not offline and not redacted and not delivered:
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
