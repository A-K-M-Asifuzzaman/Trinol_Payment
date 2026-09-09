import hashlib
import hmac
from uuid import UUID

import httpx
import pytest
from httpx import AsyncClient
from payflux.models import OutboxEvent, Payment, WebhookDelivery, WebhookEndpoint
from payflux.privacy import decrypt
from payflux.webhooks import deliver_event
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth, register
from test_payments import confirmed_payment


async def test_signed_delivery_retry_rotation_debugger_and_redelivery(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, _, _, payment = await confirmed_payment(client, db)
    org_id, application_id = str(payment.organization_id), str(payment.application_id)
    path = f"/api/v1/organizations/{org_id}/applications/{application_id}/webhooks"
    created = await client.post(
        path,
        headers=auth(owner),
        json={
            "url": "https://merchant.example/webhook",
            "subscribed_events": ["payment.confirmed"],
        },
    )
    assert created.status_code == 201, created.text
    endpoint_data = created.json()
    secret = endpoint_data["secret"]
    assert secret.startswith("whsec_")
    listed = await client.get(path, headers=auth(owner))
    assert listed.status_code == 200
    assert secret not in listed.text and "secret_encrypted" not in listed.text
    endpoint = await db.get(WebhookEndpoint, UUID(endpoint_data["id"]))
    assert endpoint and decrypt(endpoint.secret_encrypted) == secret

    requests: list[httpx.Request] = []

    def receiver(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(500 if len(requests) == 1 else 204)

    event = await db.scalar(
        select(OutboxEvent).where(OutboxEvent.event_type == "payment.confirmed")
    )
    assert event
    async with httpx.AsyncClient(transport=httpx.MockTransport(receiver)) as sender:
        with pytest.raises(RuntimeError, match="WEBHOOK_DELIVERY_FAILED"):
            await deliver_event(db, event, sender)
        await deliver_event(db, event, sender)
    assert len(requests) == 2
    assert requests[0].content == requests[1].content
    assert requests[0].headers["PayFlux-Delivery-ID"] != requests[1].headers["PayFlux-Delivery-ID"]
    timestamp = requests[1].headers["PayFlux-Timestamp"]
    expected = hmac.new(
        secret.encode(), timestamp.encode() + b"." + requests[1].content, hashlib.sha256
    ).hexdigest()
    assert requests[1].headers["PayFlux-Signature"] == f"v1={expected}"
    assert b"event_id" in requests[1].content and b"organization_id" in requests[1].content
    assert b"01812345678" not in requests[1].content and b"raw" not in requests[1].content.lower()
    assert await db.scalar(select(func.count()).select_from(Payment)) == 1

    deliveries = await client.get(f"{path}/{endpoint.id}/deliveries", headers=auth(owner))
    assert deliveries.status_code == 200
    history = deliveries.json()
    assert {item["status"] for item in history} == {"FAILED", "SUCCEEDED"}
    assert {item["attempt_number"] for item in history} == {1, 2}
    rotated = await client.post(f"{path}/{endpoint.id}/rotate", headers=auth(owner))
    assert rotated.status_code == 200 and rotated.json()["secret"] != secret
    await db.refresh(endpoint)
    assert decrypt(endpoint.secret_encrypted) == rotated.json()["secret"]

    queued = await client.post(
        f"{path}/{endpoint.id}/deliveries/{history[0]['id']}/redeliver",
        headers=auth(owner),
    )
    assert queued.status_code == 202
    clone = await db.get(OutboxEvent, UUID(queued.json()["outbox_event_id"]))
    assert clone and clone.target_endpoint_id == endpoint.id
    assert clone.payload["event_id"] == event.payload["event_id"]
    second_app = await client.post(
        f"/api/v1/organizations/{org_id}/applications",
        headers=auth(owner),
        json={"name": "Second webhook app", "environment": "test"},
    )
    second_path = f"/api/v1/organizations/{org_id}/applications/{second_app.json()['id']}/webhooks"
    second_endpoint = await client.post(
        second_path,
        headers=auth(owner),
        json={
            "url": "https://second.example/webhook",
            "subscribed_events": ["payment.confirmed"],
        },
    )
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(
                OutboxEvent(
                    organization_id=payment.organization_id,
                    application_id=payment.application_id,
                    event_type="payment.confirmed",
                    aggregate_type="payment",
                    aggregate_id=payment.id,
                    payload={"event_id": "cross-app"},
                    target_endpoint_id=UUID(second_endpoint.json()["id"]),
                )
            )
            await db.flush()
    other, _, _ = await register(client)
    assert (await client.get(path, headers=auth(other))).status_code == 403


async def test_webhook_url_rejects_private_and_credentialed_targets(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, _, _, payment = await confirmed_payment(client, db)
    path = (
        f"/api/v1/organizations/{payment.organization_id}/applications/"
        f"{payment.application_id}/webhooks"
    )
    for url in ("http://example.com/hook", "https://127.0.0.1/hook", "https://u:p@example.com"):
        response = await client.post(
            path,
            headers=auth(owner),
            json={"url": url, "subscribed_events": ["payment.confirmed"]},
        )
        assert response.status_code == 422
    assert await db.scalar(select(func.count()).select_from(WebhookDelivery)) == 0
