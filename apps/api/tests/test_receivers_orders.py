from datetime import timedelta
from uuid import UUID

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from payflux.models import Order, ReceiverAccount, now
from payflux.orders import transition
from payflux.privacy import decrypt
from payflux.providers import normalize_phone
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth, register


@pytest.mark.parametrize(
    "raw", ["01712345678", "+8801712345678", "8801712345678", "008801712345678", "01712-345678"]
)
def test_normalize_phone(raw: str) -> None:
    assert normalize_phone(raw) == "8801712345678"


@pytest.mark.parametrize(
    "raw",
    ["01212345678", "0171234567", "017123456789", "01712abc678", "017১২৩৪৫৬৭৮", "+101712345678"],
)
def test_invalid_phone(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_phone(raw)


async def test_receivers_encrypted_masked_and_scoped(client: AsyncClient, db: AsyncSession) -> None:
    owner, _, org = await register(client)
    other, _, _ = await register(client)
    path = f"/api/v1/organizations/{org}/receivers"
    body = {"label": "Personal bKash", "provider": "BKASH", "phone": "01712345678"}
    created = await client.post(path, headers=auth(owner), json=body)
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "PENDING_DEVICE"
    assert "01712345678" not in created.text
    saved = await db.get(ReceiverAccount, UUID(created.json()["id"]))
    assert saved and saved.phone_encrypted != "8801712345678"
    assert decrypt(saved.phone_encrypted) == "8801712345678"
    assert saved.phone_hash != "8801712345678"
    duplicate = await client.post(
        path, headers=auth(owner), json={**body, "phone": "+8801712345678"}
    )
    assert duplicate.status_code == 409
    assert (await client.get(path, headers=auth(other))).status_code == 403
    live = await client.get(path + "?environment=live", headers=auth(owner))
    assert live.json() == []
    assert (
        await client.post(path + f"/{created.json()['id']}/disable", headers=auth(owner))
    ).status_code == 204
    assert (await client.get(path, headers=auth(owner))).json()[0]["status"] == "DISABLED"


async def setup_order(client: AsyncClient) -> tuple[dict[str, str], str, str]:
    owner, _, org = await register(client)
    result = await client.post(
        f"/api/v1/organizations/{org}/applications",
        headers=auth(owner),
        json={"name": "Store", "environment": "test"},
    )
    assert result.status_code == 201
    return owner, org, f"/api/v1/organizations/{org}/applications/{result.json()['id']}/orders"


async def test_order_idempotency_and_cancellation(client: AsyncClient) -> None:
    owner, org, path = await setup_order(client)
    headers = {**auth(owner), "Idempotency-Key": "order-1"}
    body = {"amount_minor": 50000, "payment_reference": "shop-a7", "metadata": {"cart": 7}}
    created = await client.post(path, headers=headers, json=body)
    assert created.status_code == 201, created.text
    assert created.json()["amount_minor"] == 50000
    assert created.json()["payment_reference"] == "SHOP-A7"
    repeated = await client.post(path, headers=headers, json=body)
    assert repeated.json() == created.json()
    conflict = await client.post(path, headers=headers, json={**body, "amount_minor": 51000})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    other_app = await client.post(
        f"/api/v1/organizations/{org}/applications",
        headers=auth(owner),
        json={"name": "Live store", "environment": "live"},
    )
    other_path = f"/api/v1/organizations/{org}/applications/{other_app.json()['id']}/orders"
    assert (await client.get(other_path, headers=auth(owner))).json() == []
    assert (
        await client.get(other_path + "/" + created.json()["id"], headers=auth(owner))
    ).status_code == 404
    cancel = await client.post(path + "/" + created.json()["id"] + "/cancel", headers=auth(owner))
    assert cancel.status_code == 200 and cancel.json()["status"] == "CANCELLED"
    again = await client.post(path + "/" + created.json()["id"] + "/cancel", headers=auth(owner))
    assert again.json() == cancel.json()


async def test_user_lists_only_their_organizations(client: AsyncClient) -> None:
    owner, org, _ = await setup_order(client)
    other, _, other_org = await register(client)
    listed = await client.get("/api/v1/organizations", headers=auth(owner))
    assert listed.status_code == 200
    assert listed.json() == [{"id": org, "name": "Test shop", "role": "owner"}]
    assert other_org not in listed.text
    assert org not in (await client.get("/api/v1/organizations", headers=auth(other))).text


async def test_order_input_and_tenant_database_constraint(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, _, path = await setup_order(client)
    _, _, other_org = await register(client)
    headers = {**auth(owner), "Idempotency-Key": "test"}
    for invalid in [0, -1, True, 50.5, "50000", 1000000000001]:
        response = await client.post(path, headers=headers, json={"amount_minor": invalid})
        assert response.status_code == 422
    for metadata in [{"large": "x" * 4096}, {"a": {"b": {"c": {"d": {"e": 1}}}}}]:
        response = await client.post(
            path, headers=headers, json={"amount_minor": 50000, "metadata": metadata}
        )
        assert response.status_code == 422
    created = await client.post(path, headers=headers, json={"amount_minor": 50000})
    assert created.status_code == 201
    saved = await db.get(Order, UUID(created.json()["id"]))
    assert saved
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            saved.organization_id = UUID(other_org)
            await db.flush()


async def test_expired_order_cannot_cancel(client: AsyncClient, db: AsyncSession) -> None:
    owner, _, path = await setup_order(client)
    created = await client.post(
        path, headers={**auth(owner), "Idempotency-Key": "expired"}, json={"amount_minor": 100}
    )
    saved = await db.scalar(select(Order).where(Order.id == UUID(created.json()["id"])))
    assert saved
    saved.expires_at = now() - timedelta(seconds=1)
    await db.flush()
    response = await client.post(path + f"/{saved.id}/cancel", headers=auth(owner))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ORDER_EXPIRED"


def test_terminal_states_cannot_transition() -> None:
    for status in ["CONFIRMED", "CANCELLED", "EXPIRED", "FAILED"]:
        with pytest.raises(HTTPException):
            transition(Order(status=status), "AWAITING_PAYMENT")
