from datetime import timedelta
from uuid import UUID, uuid4

from httpx import AsyncClient
from payflux.auth import digest
from payflux.models import (
    ApiKey,
    DeviceReceiver,
    LedgerEntry,
    Order,
    OutboxEvent,
    Payment,
    PaymentMatch,
    TransactionReservation,
    UsageEvent,
    now,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth
from test_checkout_devices import setup, signed_heartbeat
from test_ingestion import observation, send


async def api_key(client: AsyncClient, owner: dict[str, str], order_path: str) -> tuple[str, str]:
    path = order_path.removesuffix("/orders") + "/api-keys"
    response = await client.post(
        path,
        headers=auth(owner),
        json={
            "name": "Verification server",
            "scopes": ["transactions.read", "orders.write"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["secret"], path


async def prepared_payment(
    client: AsyncClient, db: AsyncSession
) -> tuple[dict[str, str], str, str, dict[str, object], dict[str, object]]:
    owner, _, key, device, order_path, _ = await setup(client)
    body, headers = signed_heartbeat(key, device)
    assert (
        await client.post("/api/v1/devices/heartbeat", content=body, headers=headers)
    ).status_code == 200
    receiver = await db.scalar(
        select(DeviceReceiver.receiver_id).where(DeviceReceiver.device_id == UUID(device))
    )
    event = observation(str(receiver))
    event["payment_reference"] = "RESERVE-1"
    transaction_response = await send(client, key, device, event)
    assert transaction_response.status_code == 200, transaction_response.text
    order_response = await client.post(
        order_path,
        headers={**auth(owner), "Idempotency-Key": str(uuid4())},
        json={"amount_minor": 50000, "payment_reference": "RESERVE-1"},
    )
    order = order_response.json()
    checkout = f"/api/v1/checkout/{order['public_id']}"
    session = await client.post(checkout + "/sessions")
    sender = await client.post(
        checkout + "/sender",
        headers={"X-Checkout-Session": session.json()["token"]},
        json={"provider": "BKASH", "sender": "01812345678"},
    )
    assert sender.status_code == 200, sender.text
    secret, key_path = await api_key(client, owner, order_path)
    return owner, secret, key_path, order, transaction_response.json()["transaction"]


async def test_api_key_verify_confirm_atomic_outputs_and_privacy(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, secret, key_path, order, transaction = await prepared_payment(client, db)
    headers = {"Authorization": f"Bearer {secret}"}
    verify = await client.post(
        "/api/v1/transactions/verify",
        headers=headers,
        json={
            "payment_reference": "reserve-1",
            "expected_amount_minor": 50000,
            "expected_sender": "01812345678",
        },
    )
    assert verify.status_code == 201, verify.text
    reservation = verify.json()
    assert reservation["transaction"]["sender_masked"] == "01*****5678"
    assert "01812345678" not in verify.text
    confirm = await client.post(
        "/api/v1/transactions/confirm",
        headers=headers,
        json={
            "transaction_id": transaction["id"],
            "expected_amount_minor": 50000,
            "reservation_id": reservation["reservation_id"],
            "reservation_token": reservation["reservation_token"],
            "order_id": order["id"],
        },
    )
    assert confirm.status_code == 200, confirm.text
    assert confirm.json()["order_id"] == order["id"]
    saved_order = await db.get(Order, UUID(order["id"]))
    assert saved_order and saved_order.status == "CONFIRMED"
    for model in [Payment, PaymentMatch, OutboxEvent]:
        assert await db.scalar(select(func.count()).select_from(model)) == 1
    assert await db.scalar(select(func.count()).select_from(LedgerEntry)) == 3
    assert await db.scalar(select(func.count()).select_from(UsageEvent)) == 2
    outbox = await db.scalar(select(OutboxEvent))
    assert outbox and "raw" not in str(outbox.payload).lower()
    assert "01812345678" not in str(outbox.payload)
    assert outbox.payload["payment"]["sender_masked"] == "01*****5678"
    repeated = await client.post(
        "/api/v1/transactions/confirm",
        headers=headers,
        json={
            "transaction_id": transaction["id"],
            "expected_amount_minor": 50000,
            "reservation_id": reservation["reservation_id"],
            "reservation_token": reservation["reservation_token"],
        },
    )
    assert repeated.status_code == 409
    assert repeated.json()["error"]["code"] == "TRANSACTION_ALREADY_CONSUMED"
    key_list = await client.get(key_path, headers=auth(owner))
    assert secret not in key_list.text and "key_hash" not in key_list.text
    saved_key = await db.scalar(select(ApiKey))
    assert saved_key and saved_key.key_hash == digest(secret) and saved_key.last_used_at


async def test_reservation_errors_expiry_release_and_scope(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, secret, key_path, _, transaction = await prepared_payment(client, db)
    headers = {"Authorization": f"Bearer {secret}"}
    wrong_amount = await client.post(
        "/api/v1/transactions/verify",
        headers=headers,
        json={"transaction_id": transaction["id"], "expected_amount_minor": 1},
    )
    assert wrong_amount.status_code == 409
    verify = await client.post(
        "/api/v1/transactions/verify",
        headers=headers,
        json={"transaction_id": transaction["id"], "expected_amount_minor": 50000},
    )
    assert verify.status_code == 201
    assert (
        await client.post(
            "/api/v1/transactions/verify",
            headers=headers,
            json={"transaction_id": transaction["id"], "expected_amount_minor": 50000},
        )
    ).status_code == 409
    data = verify.json()
    mismatch = await client.post(
        "/api/v1/transactions/confirm",
        headers=headers,
        json={
            "transaction_id": transaction["id"],
            "expected_amount_minor": 50000,
            "reservation_id": data["reservation_id"],
            "reservation_token": "x" * 48,
        },
    )
    assert mismatch.status_code == 409
    saved = await db.get(TransactionReservation, UUID(data["reservation_id"]))
    assert saved
    saved.expires_at = now() - timedelta(seconds=1)
    await db.flush()
    expired = await client.post(
        "/api/v1/transactions/confirm",
        headers=headers,
        json={
            "transaction_id": transaction["id"],
            "expected_amount_minor": 50000,
            "reservation_id": data["reservation_id"],
            "reservation_token": data["reservation_token"],
        },
    )
    assert expired.status_code == 409
    assert expired.json()["error"]["code"] == "RESERVATION_EXPIRED"
    replacement = await client.post(
        "/api/v1/transactions/verify",
        headers=headers,
        json={"transaction_id": transaction["id"], "expected_amount_minor": 50000},
    )
    assert replacement.status_code == 201
    read_only = await client.post(
        key_path,
        headers=auth(owner),
        json={"name": "Read only", "scopes": ["transactions.read"]},
    )
    assert read_only.status_code == 201
    denied = await client.post(
        "/api/v1/transactions/confirm",
        headers={"Authorization": f"Bearer {read_only.json()['secret']}"},
        json={
            "transaction_id": transaction["id"],
            "expected_amount_minor": 50000,
            "reservation_id": replacement.json()["reservation_id"],
            "reservation_token": replacement.json()["reservation_token"],
        },
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "API_KEY_SCOPE_REQUIRED"
    keys = (await client.get(key_path, headers=auth(owner))).json()
    key_id = next(item["id"] for item in keys if item["prefix"] == secret[:16])
    assert (
        await client.post(f"{key_path}/{key_id}/revoke", headers=auth(owner))
    ).status_code == 204
    assert (
        await client.post(
            "/api/v1/transactions/verify",
            headers=headers,
            json={"transaction_id": transaction["id"], "expected_amount_minor": 50000},
        )
    ).status_code == 401
