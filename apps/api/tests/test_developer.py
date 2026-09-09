from uuid import uuid4

import pytest
from httpx import AsyncClient
from payflux.config import settings
from payflux.models import ApiRequestLog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth, register
from test_checkout_devices import new_checkout, setup, signed_heartbeat


async def create_key(
    client: AsyncClient, owner: dict[str, str], order_path: str, scopes: list[str]
) -> tuple[str, str]:
    key_path = order_path.removesuffix("/orders") + "/api-keys"
    response = await client.post(
        key_path, headers=auth(owner), json={"name": "Merchant server", "scopes": scopes}
    )
    assert response.status_code == 201, response.text
    return response.json()["secret"], key_path


async def ready_order(client: AsyncClient):
    owner, org, private_key, device_id, order_path, _ = await setup(client)
    body, headers = signed_heartbeat(private_key, device_id)
    assert (
        await client.post("/api/v1/devices/heartbeat", content=body, headers=headers)
    ).status_code == 200
    checkout, session_headers, order = await new_checkout(client, owner, order_path)
    sender = await client.post(
        checkout + "/sender",
        headers=session_headers,
        json={"provider": "BKASH", "sender": "01812345678"},
    )
    assert sender.status_code == 200, sender.text
    application_id = order_path.split("/")[-2]
    return owner, org, application_id, order


async def test_scoped_merchant_routes_and_privacy_safe_logs(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, org, _, _, order_path, _ = await setup(client)
    secret, key_path = await create_key(
        client,
        owner,
        order_path,
        ["orders.read", "orders.write", "payments.read", "transactions.read", "webhooks.manage"],
    )
    headers = {"Authorization": f"Bearer {secret}"}
    created = await client.post(
        "/api/v1/orders",
        headers={**headers, "Idempotency-Key": "merchant-order-1"},
        json={"amount_minor": 50000},
    )
    assert created.status_code == 201, created.text
    assert [row["id"] for row in (await client.get("/api/v1/orders", headers=headers)).json()] == [
        created.json()["id"]
    ]
    assert (await client.get(f"/api/v1/orders/{created.json()['id']}", headers=headers)).json()[
        "id"
    ] == created.json()["id"]
    assert (await client.get("/api/v1/payments", headers=headers)).json() == []
    assert (await client.get("/api/v1/transactions", headers=headers)).json() == []
    webhook = await client.post(
        "/api/v1/webhooks",
        headers=headers,
        json={"url": "https://example.com/payflux", "subscribed_events": ["payment.confirmed"]},
    )
    assert webhook.status_code == 201 and webhook.json()["secret"].startswith("whsec_")
    listed = await client.get("/api/v1/webhooks", headers=headers)
    assert listed.status_code == 200 and len(listed.json()) == 1
    logs = await client.get(key_path.replace("api-keys", "api-logs"), headers=auth(owner))
    assert logs.status_code == 200
    assert len(logs.json()) == 7
    assert secret not in logs.text and "Authorization" not in logs.text
    assert await db.scalar(select(func.count()).select_from(ApiRequestLog)) == 7

    live_app = await client.post(
        f"/api/v1/organizations/{org}/applications",
        headers=auth(owner),
        json={"name": "Live store", "environment": "live"},
    )
    live_key_path = f"/api/v1/organizations/{org}/applications/{live_app.json()['id']}/api-keys"
    live_key = await client.post(
        live_key_path,
        headers=auth(owner),
        json={"name": "Live server", "scopes": ["orders.read"]},
    )
    assert live_key.status_code == 201
    assert live_key.json()["secret"].startswith("pf_live_")
    live_orders = await client.get(
        "/api/v1/orders",
        headers={"Authorization": f"Bearer {live_key.json()['secret']}"},
    )
    assert live_orders.status_code == 200 and live_orders.json() == []

    read_only, _ = await create_key(client, owner, order_path, ["orders.read"])
    denied = await client.post(
        "/api/v1/orders",
        headers={"Authorization": f"Bearer {read_only}", "Idempotency-Key": "denied"},
        json={"amount_minor": 1},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "API_KEY_SCOPE_REQUIRED"


@pytest.mark.parametrize(
    ("scenario", "decision", "outcomes"),
    [
        ("success", "AUTO_MATCH", ["DETECTED"]),
        ("wrong_sender", "MANUAL_REVIEW", ["DETECTED"]),
        ("underpay", "MANUAL_REVIEW", ["DETECTED"]),
        ("overpay", "MANUAL_REVIEW", ["DETECTED"]),
        ("duplicate", "AUTO_MATCH", ["DETECTED", "DUPLICATE"]),
        ("delayed", "NO_MATCH", ["DETECTED"]),
        ("unmatched", "NO_MATCH", ["DETECTED"]),
    ],
)
async def test_simulator_uses_canonical_pipeline(
    client: AsyncClient, scenario: str, decision: str, outcomes: list[str]
) -> None:
    owner, org, app, order = await ready_order(client)
    response = await client.post(
        f"/api/v1/organizations/{org}/applications/{app}/simulator",
        headers=auth(owner),
        json={"order_id": order["id"], "scenario": scenario},
    )
    assert response.status_code == 200, response.text
    assert response.json()["outcomes"] == outcomes
    assert response.json()["transaction"]["source"] == "SIMULATOR"
    assert response.json()["reconciliation"]["decision"] == decision


async def test_simulator_rejects_live_app(client: AsyncClient) -> None:
    owner, org, _, _, _, _ = await setup(client)
    live = await client.post(
        f"/api/v1/organizations/{org}/applications",
        headers=auth(owner),
        json={"name": "Live", "environment": "live"},
    )
    response = await client.post(
        f"/api/v1/organizations/{org}/applications/{live.json()['id']}/simulator",
        headers=auth(owner),
        json={"order_id": str(uuid4()), "scenario": "success"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "SIMULATOR_TEST_ONLY"


async def test_simulator_starts_test_order_without_physical_device(client: AsyncClient) -> None:
    owner, _, org = await register(client)
    app = await client.post(
        f"/api/v1/organizations/{org}/applications",
        headers=auth(owner),
        json={"name": "Simulator store", "environment": "test"},
    )
    receiver = await client.post(
        f"/api/v1/organizations/{org}/receivers",
        headers=auth(owner),
        json={"label": "Test receiver", "provider": "BKASH", "phone": "01712345678"},
    )
    order = await client.post(
        f"/api/v1/organizations/{org}/applications/{app.json()['id']}/orders",
        headers={**auth(owner), "Idempotency-Key": "simulator-no-device"},
        json={"amount_minor": 50000, "payment_reference": "SIM-NO-DEVICE"},
    )
    response = await client.post(
        f"/api/v1/organizations/{org}/applications/{app.json()['id']}/simulator",
        headers=auth(owner),
        json={
            "order_id": order.json()["id"],
            "receiver_id": receiver.json()["id"],
            "sender": "01812345678",
            "scenario": "success",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["reconciliation"]["decision"] == "AUTO_MATCH"


async def test_api_key_rate_limit_is_per_key(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, _, _, _, order_path, _ = await setup(client)
    secret, _ = await create_key(client, owner, order_path, ["orders.read"])
    monkeypatch.setattr(settings, "api_attempts_per_minute", 1)
    headers = {"Authorization": f"Bearer {secret}"}
    assert (await client.get("/api/v1/orders", headers=headers)).status_code == 200
    limited = await client.get("/api/v1/orders", headers=headers)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"
