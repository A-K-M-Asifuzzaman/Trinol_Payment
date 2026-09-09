import hashlib
import json
import time
from datetime import timedelta
from uuid import UUID, uuid4

from httpx import AsyncClient
from payflux.devices import device_message
from payflux.models import DeviceReceiver, IncomingTransaction, TransactionObservation, now
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth
from test_checkout_devices import setup, sign


def observation(receiver: str) -> dict:
    return {
        "event_id": str(uuid4()),
        "receiver_id": receiver,
        "provider": "BKASH",
        "sender": "01812345678",
        "amount_minor": 50000,
        "currency": "BDT",
        "provider_transaction_id": "TX" + uuid4().hex.upper(),
        "payment_reference": "ORDER-1",
        "occurred_at": now().isoformat(),
        "source_hash": hashlib.sha256(uuid4().bytes).hexdigest(),
        "parser_version": "fixture-1",
        "confidence": 100,
        "source": "SIMULATOR",
    }


def signed_event(key, device_id: str, data: dict):
    body = json.dumps(data).encode()
    timestamp, nonce = int(time.time()), uuid4().hex
    headers = {
        "Content-Type": "application/json",
        "X-Device-ID": device_id,
        "X-Device-Timestamp": str(timestamp),
        "X-Device-Nonce": nonce,
        "X-Device-Signature": sign(
            key,
            device_message(
                "POST", "/api/v1/devices/events", UUID(device_id), timestamp, nonce, body
            ),
        ),
    }
    return body, headers


async def send(client, key, device_id, data):
    body, headers = signed_event(key, device_id, data)
    return await client.post("/api/v1/devices/events", content=body, headers=headers)


async def test_signed_ingestion_replay_dedup_conflict_and_privacy(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, org, key, device, _, _ = await setup(client)
    receiver = await db.scalar(
        select(DeviceReceiver.receiver_id).where(DeviceReceiver.device_id == UUID(device))
    )
    data = observation(str(receiver))
    body, headers = signed_event(key, device, data)
    changed = await client.post(
        "/api/v1/devices/events", content=body.replace(b"50000", b"50001"), headers=headers
    )
    assert changed.status_code == 401
    result = await client.post("/api/v1/devices/events", content=body, headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["transaction"]["status"] == "AVAILABLE"
    transaction_id = result.json()["transaction"]["id"]
    assert "01812345678" not in result.text and "8801812345678" not in result.text
    assert result.json()["transaction"]["sender_masked"] == "01*****5678"
    assert (
        await client.post("/api/v1/devices/events", content=body, headers=headers)
    ).status_code == 409
    duplicate = await send(client, key, device, data)
    assert duplicate.json()["outcome"] == "DUPLICATE"
    assert duplicate.json()["transaction"]["id"] == transaction_id
    reused = await send(client, key, device, {**data, "amount_minor": 50001})
    assert reused.status_code == 409 and reused.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    conflict = await send(
        client, key, device, {**data, "event_id": str(uuid4()), "amount_minor": 50001}
    )
    assert conflict.json()["outcome"] == "DUPLICATE_CONFLICT"
    assert conflict.json()["transaction"]["status"] == "REVIEW"
    assert await db.scalar(select(func.count()).select_from(IncomingTransaction)) == 1
    assert await db.scalar(select(func.count()).select_from(TransactionObservation)) == 2
    stored = await db.scalar(select(TransactionObservation).limit(1))
    assert stored and data["sender"] not in stored.normalized_encrypted
    listed = await client.get(f"/api/v1/organizations/{org}/transactions", headers=auth(owner))
    assert (
        len(listed.json()) == 1
        and "encrypted" not in listed.text
        and "source_hash" not in listed.text
    )
    raw = await send(client, key, device, {**data, "raw_sms": "secret OTP"})
    assert raw.status_code == 422 and "secret" not in raw.text


async def test_ingestion_tenant_live_and_uncertainty_guards(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, org, key, device, _, _ = await setup(client)
    other, other_org, other_key, other_device, _, _ = await setup(client, live=True)
    receiver = await db.scalar(
        select(DeviceReceiver.receiver_id).where(DeviceReceiver.device_id == UUID(device))
    )
    live_receiver = await db.scalar(
        select(DeviceReceiver.receiver_id).where(DeviceReceiver.device_id == UUID(other_device))
    )
    assert (await send(client, key, device, observation(str(live_receiver)))).status_code == 403
    denied = await send(client, other_key, other_device, observation(str(live_receiver)))
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "FEATURE_DISABLED"
    data = {
        **observation(str(receiver)),
        "provider_transaction_id": None,
        "occurred_at": (now() - timedelta(days=8)).isoformat(),
        "confidence": 40,
    }
    result = await send(client, key, device, data)
    assert result.status_code == 200, result.text
    tx = result.json()["transaction"]
    assert tx["status"] == "REVIEW"
    assert set(tx["reason_codes"]) == {
        "MISSING_PROVIDER_ID",
        "PARSER_UNCERTAIN",
        "LATE_OBSERVATION",
    }
    assert (
        await client.get(
            f"/api/v1/organizations/{org}/transactions/{tx['id']}", headers=auth(other)
        )
    ).status_code == 403
    assert (
        await client.get(
            f"/api/v1/organizations/{other_org}/transactions/{tx['id']}", headers=auth(other)
        )
    ).status_code == 404
    assert (
        await client.get(
            f"/api/v1/organizations/{org}/transactions?environment=live", headers=auth(owner)
        )
    ).json() == []


async def test_two_device_concurrent_ingestion(monkeypatch) -> None:
    import asyncio
    import os

    from cryptography.fernet import Fernet
    from payflux.config import settings
    from payflux.models import (
        AuditLog,
        Device,
        LedgerEntry,
        Organization,
        ReceiverAccount,
        RiskEvent,
    )
    from payflux.privacy import encrypt, phone_fingerprint
    from payflux.transactions import ObservationInput, ingest
    from pydantic import SecretStr
    from sqlalchemy import delete, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    url = os.environ["PAYFLUX_TEST_DATABASE_URL"]
    assert (make_url(url).database or "").endswith("_test")
    monkeypatch.setattr(settings, "data_encryption_key", SecretStr(Fernet.generate_key().decode()))
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    org_id, receiver_id, device_ids = uuid4(), uuid4(), [uuid4(), uuid4()]
    try:
        async with factory() as db:
            db.add(Organization(id=org_id, name="Race test"))
            await db.flush()
            db.add(
                ReceiverAccount(
                    id=receiver_id,
                    organization_id=org_id,
                    provider="BKASH",
                    environment="test",
                    label="Test",
                    phone_encrypted=encrypt("8801712345678"),
                    phone_hash=phone_fingerprint("8801712345678"),
                    last4="5678",
                )
            )
            for device_id in device_ids:
                db.add(
                    Device(
                        id=device_id,
                        organization_id=org_id,
                        installation_id=uuid4(),
                        device_uuid=uuid4(),
                        public_key="domain-test-only",
                        key_fingerprint=hashlib.sha256(device_id.bytes).hexdigest(),
                        label="Test",
                        model="Test",
                        app_version="test-1",
                    )
                )
            await db.flush()
            for device_id in device_ids:
                db.add(
                    DeviceReceiver(
                        organization_id=org_id, receiver_id=receiver_id, device_id=device_id
                    )
                )
            await db.commit()
        data = observation(str(receiver_id))

        async def submit(device_id):
            async with factory() as db:
                device = await db.get(Device, device_id)
                row, outcome = await ingest(
                    db, device, ObservationInput(**{**data, "event_id": uuid4()})
                )
                await db.commit()
                return row.id, outcome

        results = await asyncio.gather(*(submit(device) for device in device_ids))
        assert len({result[0] for result in results}) == 1
        assert {result[1] for result in results} == {"DETECTED", "DUPLICATE"}
        async with factory() as db:
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(IncomingTransaction)
                    .where(IncomingTransaction.organization_id == org_id)
                )
                == 1
            )
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(TransactionObservation)
                    .where(TransactionObservation.organization_id == org_id)
                )
                == 2
            )
    finally:
        async with factory() as db:
            await db.execute(
                text(
                    "ALTER TABLE ledger_entries DISABLE TRIGGER "
                    "ledger_entries_no_update_delete"
                )
            )
            for model in [
                RiskEvent,
                LedgerEntry,
                TransactionObservation,
                IncomingTransaction,
                AuditLog,
                DeviceReceiver,
                Device,
                ReceiverAccount,
            ]:
                await db.execute(delete(model).where(model.organization_id == org_id))
            await db.execute(
                text(
                    "ALTER TABLE ledger_entries ENABLE TRIGGER "
                    "ledger_entries_no_update_delete"
                )
            )
            await db.execute(delete(Organization).where(Organization.id == org_id))
            await db.commit()
        await engine.dispose()


async def test_missing_id_fallback_keeps_ambiguous_observations(
    client: AsyncClient, db: AsyncSession
) -> None:
    _, _, key, device, _, _ = await setup(client)
    receiver = await db.scalar(
        select(DeviceReceiver.receiver_id).where(DeviceReceiver.device_id == UUID(device))
    )
    first = {**observation(str(receiver)), "provider_transaction_id": None}
    result = await send(client, key, device, first)
    assert result.json()["transaction"]["status"] == "REVIEW"
    second = {
        **first,
        "event_id": str(uuid4()),
        "source_hash": hashlib.sha256(b"different source formatting").hexdigest(),
    }
    other = await send(client, key, device, second)
    assert other.json()["transaction"]["id"] != result.json()["transaction"]["id"]
    assert "POSSIBLE_DUPLICATE" in other.json()["transaction"]["reason_codes"]
    assert other.json()["transaction"]["status"] == "REVIEW"


async def test_reference_lookup_is_scoped_and_rejects_ambiguity(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, org, key, device, order_path, _ = await setup(client)
    receiver = await db.scalar(
        select(DeviceReceiver.receiver_id).where(DeviceReceiver.device_id == UUID(device))
    )
    first = observation(str(receiver))
    first["payment_reference"] = "SHARED-REF"
    created = await send(client, key, device, first)
    assert created.status_code == 200
    second = observation(str(receiver))
    second["payment_reference"] = "SHARED-REF"
    second["sender"] = "01912345678"
    assert (await send(client, key, device, second)).status_code == 200
    lookup_path = order_path.removesuffix("/orders") + "/transactions/lookup"
    ambiguous = await client.post(
        lookup_path,
        headers=auth(owner),
        json={"payment_reference": "shared-ref", "expected_amount_minor": 50000},
    )
    assert ambiguous.status_code == 409
    assert ambiguous.json()["error"]["code"] == "TRANSACTION_AMBIGUOUS"
    resolved = await client.post(
        lookup_path,
        headers=auth(owner),
        json={
            "payment_reference": "shared-ref",
            "expected_amount_minor": 50000,
            "expected_sender": "01812345678",
            "provider": "BKASH",
            "receiver_id": str(receiver),
        },
    )
    assert resolved.status_code == 200
    assert resolved.json()["id"] == created.json()["transaction"]["id"]
    assert "01812345678" not in resolved.text
    by_provider_id = await client.post(
        lookup_path,
        headers=auth(owner),
        json={
            "provider_transaction_id": first["provider_transaction_id"].lower(),
            "expected_amount_minor": 50000,
        },
    )
    assert by_provider_id.status_code == 200
    mismatch = await client.post(
        lookup_path,
        headers=auth(owner),
        json={"transaction_id": resolved.json()["id"], "expected_amount_minor": 1},
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "AMOUNT_MISMATCH"
    invalid = await client.post(
        lookup_path,
        headers=auth(owner),
        json={
            "transaction_id": resolved.json()["id"],
            "payment_reference": "SHARED-REF",
            "expected_amount_minor": 50000,
        },
    )
    assert invalid.status_code == 422
    other, _, _, _, other_path, _ = await setup(client)
    hidden = await client.post(
        other_path.removesuffix("/orders") + "/transactions/lookup",
        headers=auth(other),
        json={"transaction_id": resolved.json()["id"], "expected_amount_minor": 50000},
    )
    assert hidden.status_code == 404
