from datetime import timedelta
from uuid import UUID, uuid4

from httpx import AsyncClient
from payflux.models import (
    Device,
    DeviceReceiver,
    LedgerEntry,
    Order,
    OutboxEvent,
    TransactionObservation,
    now,
)
from payflux.outbox_worker import (
    RETRY_SECONDS,
    claim_event,
    expire_orders,
    finish_event,
    mark_offline_devices,
    redact_observations,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth
from test_checkout_devices import setup, signed_heartbeat
from test_ingestion import observation, send


async def test_maintenance_jobs_and_outbox_retry_are_durable(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, _, key, device_id, order_path, _ = await setup(client)
    order_response = await client.post(
        order_path,
        headers={**auth(owner), "Idempotency-Key": str(uuid4())},
        json={"amount_minor": 50000},
    )
    assert order_response.status_code == 201
    order = await db.get(Order, UUID(order_response.json()["id"]))
    assert order
    order.expires_at = now() - timedelta(seconds=1)
    assert await expire_orders(db) == 1
    await db.refresh(order)
    assert order.status == "EXPIRED"
    assert await db.scalar(
        select(LedgerEntry.id).where(
            LedgerEntry.order_id == order.id,
            LedgerEntry.entry_type == "ORDER_EXPIRED",
        )
    )

    heartbeat_body, heartbeat_headers = signed_heartbeat(key, device_id)
    assert (
        await client.post(
            "/api/v1/devices/heartbeat",
            content=heartbeat_body,
            headers=heartbeat_headers,
        )
    ).status_code == 200
    receiver_id = await db.scalar(
        select(DeviceReceiver.receiver_id).where(DeviceReceiver.device_id == UUID(device_id))
    )
    assert receiver_id
    ingested = await send(client, key, device_id, observation(str(receiver_id)))
    assert ingested.status_code == 200
    saved_observation = await db.scalar(select(TransactionObservation))
    assert saved_observation and saved_observation.normalized_encrypted
    saved_observation.created_at = now() - timedelta(days=31)
    await db.flush()
    assert await redact_observations(db) == 1
    await db.refresh(saved_observation)
    assert saved_observation.normalized_encrypted is None
    device = await db.get(Device, UUID(device_id))
    assert device
    device.last_seen_at = now() - timedelta(minutes=10)
    await db.flush()
    assert await mark_offline_devices(db) == 1
    await db.refresh(device)
    assert device.offline_notified_at
    assert await db.scalar(
        select(OutboxEvent.id).where(
            OutboxEvent.aggregate_id == device.id,
            OutboxEvent.event_type == "device.offline",
        )
    )
    recovered_body, recovered_headers = signed_heartbeat(key, device_id)
    assert (
        await client.post(
            "/api/v1/devices/heartbeat",
            content=recovered_body,
            headers=recovered_headers,
        )
    ).status_code == 200
    await db.refresh(device)
    assert device.offline_notified_at is None
    assert await db.scalar(
        select(OutboxEvent.id).where(
            OutboxEvent.aggregate_id == device.id,
            OutboxEvent.event_type == "device.recovered",
        )
    )
    queued = list(await db.scalars(select(OutboxEvent).order_by(OutboxEvent.created_at)))
    for extra in queued[1:]:
        extra.status, extra.finished_at = "PROCESSED", now()
    await db.flush()

    claim = await claim_event(db)
    assert claim
    event_id, lock_token = claim
    claimed = await db.get(OutboxEvent, event_id)
    assert claimed and claimed.status == "PROCESSING" and claimed.attempts == 1
    await finish_event(db, event_id, uuid4(), True)
    await db.refresh(claimed)
    assert claimed.status == "PROCESSING"
    await finish_event(db, event_id, lock_token, False)
    await db.refresh(claimed)
    assert claimed.status == "PENDING"
    assert (
        RETRY_SECONDS[0] - 1 <= (claimed.available_at - now()).total_seconds() <= RETRY_SECONDS[0]
    )
    for delay in RETRY_SECONDS[1:]:
        claimed.available_at = now() - timedelta(seconds=1)
        await db.flush()
        next_claim = await claim_event(db)
        assert next_claim
        await finish_event(db, *next_claim, False)
        await db.refresh(claimed)
        assert delay - 1 <= (claimed.available_at - now()).total_seconds() <= delay
    claimed.available_at = now() - timedelta(seconds=1)
    await db.flush()
    final_claim = await claim_event(db)
    assert final_claim
    await finish_event(db, *final_claim, False)
    await db.refresh(claimed)
    assert claimed.status == "DEAD" and claimed.finished_at
