import base64
import hashlib
import json
import time
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from httpx import AsyncClient
from payflux import checkout
from payflux.devices import device_message, pairing_message
from payflux.models import CheckoutSession, Device, DevicePairing, Order, now
from payflux.privacy import decrypt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth, register


def sign(key: ec.EllipticCurvePrivateKey, payload: bytes) -> str:
    return base64.b64encode(key.sign(payload, ec.ECDSA(hashes.SHA256()))).decode()


def signed_heartbeat(
    key: ec.EllipticCurvePrivateKey,
    device_id: str,
    *,
    timestamp: int | None = None,
    ready: bool = True,
) -> tuple[bytes, dict[str, str]]:
    body = json.dumps(
        {
            "queue_depth": 0,
            "background_ready": ready,
            "parser_version": "test-1",
            "app_version": "test-1",
        }
    ).encode()
    stamp = timestamp if timestamp is not None else int(time.time())
    nonce = uuid4().hex
    signature = sign(
        key,
        device_message("POST", "/api/v1/devices/heartbeat", UUID(device_id), stamp, nonce, body),
    )
    return body, {
        "Content-Type": "application/json",
        "X-Device-ID": device_id,
        "X-Device-Timestamp": str(stamp),
        "X-Device-Nonce": nonce,
        "X-Device-Signature": signature,
    }


async def setup(client: AsyncClient, *, live: bool = False, limit: int | None = None):
    owner, _, org = await register(client)
    account = await client.post(
        f"/api/v1/organizations/{org}/receivers",
        headers=auth(owner),
        json={
            "label": "Device test",
            "provider": "BKASH",
            "phone": "01712345678",
            "environment": "live" if live else "test",
            "soft_daily_limit_minor": limit,
        },
    )
    assert account.status_code == 201, account.text
    receiver_id = account.json()["id"]
    pairing = await client.post(
        f"/api/v1/organizations/{org}/devices/pairings",
        headers=auth(owner),
        json={"receiver_id": receiver_id},
    )
    assert pairing.status_code == 201, pairing.text
    data = pairing.json()
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    installation, device_uuid = uuid4(), uuid4()
    proof = sign(
        key,
        pairing_message(
            UUID(data["pairing_id"]),
            data["challenge"],
            installation,
            device_uuid,
            hashlib.sha256(public).hexdigest(),
        ),
    )
    request = {
        "pairing_id": data["pairing_id"],
        "token": data["token"],
        "installation_id": str(installation),
        "device_uuid": str(device_uuid),
        "public_key": base64.b64encode(public).decode(),
        "signature": proof,
        "label": "Test device",
        "model": "Simulator",
        "app_version": "test-1",
    }
    paired = await client.post("/api/v1/devices/pair", json=request)
    assert paired.status_code == 201, paired.text
    app = await client.post(
        f"/api/v1/organizations/{org}/applications", headers=auth(owner), json={"name": "Store"}
    )
    path = f"/api/v1/organizations/{org}/applications/{app.json()['id']}/orders"
    return owner, org, key, paired.json()["id"], path, request


async def new_checkout(client: AsyncClient, owner: dict[str, str], path: str):
    order = await client.post(
        path, headers={**auth(owner), "Idempotency-Key": str(uuid4())}, json={"amount_minor": 50000}
    )
    assert order.status_code == 201
    public_id = order.json()["public_id"]
    base = f"/api/v1/checkout/{public_id}"
    session = await client.post(base + "/sessions")
    assert session.status_code == 201, session.text
    return base, {"X-Checkout-Session": session.json()["token"]}, order.json()


async def test_signed_heartbeat_replay_mutation_and_revocation(client: AsyncClient) -> None:
    owner, org, key, device_id, _, request = await setup(client)
    replay_pair = await client.post("/api/v1/devices/pair", json=request)
    assert replay_pair.status_code == 401
    body, headers = signed_heartbeat(key, device_id)
    changed = await client.post(
        "/api/v1/devices/heartbeat", content=body.replace(b"test-1", b"test-2"), headers=headers
    )
    assert changed.status_code == 401
    accepted = await client.post("/api/v1/devices/heartbeat", content=body, headers=headers)
    assert accepted.status_code == 200, accepted.text
    replay = await client.post("/api/v1/devices/heartbeat", content=body, headers=headers)
    assert replay.status_code == 409 and replay.json()["error"]["code"] == "REPLAY_DETECTED"
    old_body, old_headers = signed_heartbeat(key, device_id, timestamp=int(time.time()) - 301)
    assert (
        await client.post("/api/v1/devices/heartbeat", content=old_body, headers=old_headers)
    ).status_code == 401
    revoked = await client.post(
        f"/api/v1/organizations/{org}/devices/{device_id}/revoke", headers=auth(owner)
    )
    assert revoked.status_code == 204
    body, headers = signed_heartbeat(key, device_id)
    denied = await client.post("/api/v1/devices/heartbeat", content=body, headers=headers)
    assert denied.status_code == 401 and denied.json()["error"]["code"] == "DEVICE_REVOKED"


async def test_checkout_health_sender_lock_and_no_confirmation(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, org, key, device_id, path, _ = await setup(client)
    base, headers, order = await new_checkout(client, owner, path)
    payload = {"provider": "BKASH", "sender": "01812345678"}
    assert (await client.get(base)).json()["available_providers"] == []
    assert (await client.post(base + "/sender", headers=headers, json=payload)).status_code == 409
    body, signed = signed_heartbeat(key, device_id)
    assert (
        await client.post("/api/v1/devices/heartbeat", content=body, headers=signed)
    ).status_code == 200
    view = (await client.get(base)).json()
    assert view["available_providers"] == ["BKASH"] and view["receiver"] is None
    started = await client.post(base + "/sender", headers=headers, json=payload)
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "AWAITING_PAYMENT"
    assert started.json()["receiver"]["phone"] == "8801712345678"
    assert "01812345678" not in started.text
    repeated = await client.post(base + "/sender", headers=headers, json=payload)
    assert repeated.status_code == 200
    changed = await client.post(
        base + "/sender", headers=headers, json={**payload, "sender": "01912345678"}
    )
    assert changed.status_code == 409
    saved = await db.get(Order, UUID(order["id"]))
    assert saved and saved.sender_encrypted
    assert decrypt(saved.sender_encrypted) == "8801812345678"
    assert saved.status == "AWAITING_PAYMENT"
    secret = await db.scalar(select(CheckoutSession).where(CheckoutSession.order_id == saved.id))
    assert secret and secret.token_hash != headers["X-Checkout-Session"]
    offline = await db.get(Device, UUID(device_id))
    assert offline
    offline.last_seen_at = now() - timedelta(minutes=3)
    await db.flush()
    assert (await client.get(base)).json()["receiver"] is None


async def test_cross_tenant_pairing_and_cross_order_session(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, org, _, device_id, path, request = await setup(client)
    stranger, _, other_org = await register(client)
    pair = await db.get(DevicePairing, UUID(request["pairing_id"]))
    assert pair
    denied = await client.post(
        f"/api/v1/organizations/{other_org}/devices/pairings",
        headers=auth(stranger),
        json={"receiver_id": str(pair.receiver_id)},
    )
    assert denied.status_code == 404
    assert (
        await client.post(
            f"/api/v1/organizations/{org}/devices/{device_id}/revoke", headers=auth(stranger)
        )
    ).status_code == 403
    _, first_headers, _ = await new_checkout(client, owner, path)
    base, _, _ = await new_checkout(client, owner, path)
    assert (
        await client.post(
            base + "/sender",
            headers=first_headers,
            json={"provider": "BKASH", "sender": "01812345678"},
        )
    ).status_code == 401


async def test_test_live_receivers_never_mix(client: AsyncClient) -> None:
    owner, _, key, device_id, path, _ = await setup(client, live=True)
    body, signed = signed_heartbeat(key, device_id)
    await client.post("/api/v1/devices/heartbeat", content=body, headers=signed)
    base, headers, _ = await new_checkout(client, owner, path)
    assert (await client.get(base)).json()["available_providers"] == []
    assert (
        await client.post(
            base + "/sender", headers=headers, json={"provider": "BKASH", "sender": "01812345678"}
        )
    ).status_code == 409


async def test_soft_limit_and_expiry(client: AsyncClient, db: AsyncSession) -> None:
    owner, _, key, device_id, path, _ = await setup(client, limit=50000)
    body, signed = signed_heartbeat(key, device_id)
    await client.post("/api/v1/devices/heartbeat", content=body, headers=signed)
    first, first_headers, order = await new_checkout(client, owner, path)
    second, second_headers, _ = await new_checkout(client, owner, path)
    payload = {"provider": "BKASH", "sender": "01812345678"}
    assert (
        await client.post(first + "/sender", headers=first_headers, json=payload)
    ).status_code == 200
    assert (
        await client.post(second + "/sender", headers=second_headers, json=payload)
    ).status_code == 409
    saved = await db.get(Order, UUID(order["id"]))
    assert saved
    saved.expires_at = now() - timedelta(seconds=1)
    await db.flush()
    expired = await client.get(first)
    assert expired.json()["status"] == "EXPIRED" and expired.json()["receiver"] is None
    assert (
        await client.post(first + "/sender", headers=first_headers, json=payload)
    ).status_code == 409
    assert (
        await client.post(second + "/sender", headers=second_headers, json=payload)
    ).status_code == 200


async def test_sse_terminal_status_contains_no_private_data(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, _, _, _, path, _ = await setup(client)
    _, _, result = await new_checkout(client, owner, path)
    order = await db.get(Order, UUID(result["id"]))
    assert order
    order.status = "CANCELLED"
    await db.flush()

    class SessionContext:
        async def __aenter__(self):
            return db

        async def __aexit__(self, *args):
            pass

    monkeypatch.setattr(checkout, "session_factory", SessionContext)
    emitted = [event async for event in checkout.status_events(UUID(result["public_id"]))]
    assert emitted == ['event: status\ndata: {"status": "CANCELLED"}\n\n']


async def test_pairing_challenge_expiry_and_disabled_receiver(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, org, _, _, _, initial = await setup(client)
    used = await db.get(DevicePairing, UUID(initial["pairing_id"]))
    assert used
    receiver_id = str(used.receiver_id)

    async def fresh():
        response = await client.post(
            f"/api/v1/organizations/{org}/devices/pairings",
            headers=auth(owner),
            json={"receiver_id": receiver_id},
        )
        assert response.status_code == 201
        return response.json()

    pairing = await fresh()
    request = {**initial, "pairing_id": pairing["pairing_id"], "token": pairing["token"]}
    bad_proof = await client.post("/api/v1/devices/pair", json=request)
    assert bad_proof.status_code == 401
    assert bad_proof.json()["error"]["code"] == "DEVICE_SIGNATURE_INVALID"
    stored = await db.get(DevicePairing, UUID(pairing["pairing_id"]))
    assert stored
    stored.expires_at = now() - timedelta(seconds=1)
    await db.flush()
    expired = await client.post("/api/v1/devices/pair", json=request)
    assert expired.status_code == 401 and expired.json()["error"]["code"] == "PAIRING_INVALID"
    pairing = await fresh()
    assert (
        await client.post(
            f"/api/v1/organizations/{org}/receivers/{receiver_id}/disable", headers=auth(owner)
        )
    ).status_code == 204
    disabled = await client.post(
        "/api/v1/devices/pair",
        json={**request, "pairing_id": pairing["pairing_id"], "token": pairing["token"]},
    )
    assert disabled.status_code == 409


async def test_expired_checkout_session(client: AsyncClient, db: AsyncSession) -> None:
    owner, _, _, _, path, _ = await setup(client)
    base, headers, order = await new_checkout(client, owner, path)
    session = await db.scalar(
        select(CheckoutSession).where(CheckoutSession.order_id == UUID(order["id"]))
    )
    assert session
    session.expires_at = now() - timedelta(seconds=1)
    await db.flush()
    response = await client.post(
        base + "/sender", headers=headers, json={"provider": "BKASH", "sender": "01812345678"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "CHECKOUT_SESSION_INVALID"


async def test_live_checkout_fails_closed_until_confirmation_ships(client: AsyncClient) -> None:
    owner, _, org = await register(client)
    app = await client.post(
        f"/api/v1/organizations/{org}/applications",
        headers=auth(owner),
        json={"name": "Live store", "environment": "live"},
    )
    order = await client.post(
        f"/api/v1/organizations/{org}/applications/{app.json()['id']}/orders",
        headers={**auth(owner), "Idempotency-Key": "live"},
        json={"amount_minor": 50000},
    )
    base = f"/api/v1/checkout/{order.json()['public_id']}"
    for method, path in [("GET", base), ("POST", base + "/sessions")]:
        response = await client.request(method, path)
        assert (
            response.status_code == 403 and response.json()["error"]["code"] == "FEATURE_DISABLED"
        )
