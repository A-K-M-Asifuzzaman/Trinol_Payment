from uuid import UUID

import pytest
from httpx import AsyncClient
from payflux.models import LedgerEntry, Payment
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth, register
from test_consumption import prepared_payment


async def confirmed_payment(client: AsyncClient, db: AsyncSession):
    owner, secret, _, order, transaction = await prepared_payment(client, db)
    headers = {"Authorization": f"Bearer {secret}"}
    reservation = (
        await client.post(
            "/api/v1/transactions/verify",
            headers=headers,
            json={"transaction_id": transaction["id"], "expected_amount_minor": 50000},
        )
    ).json()
    response = await client.post(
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
    assert response.status_code == 200, response.text
    payment = response.json()
    saved = await db.get(Payment, UUID(payment["id"]))
    assert saved
    return owner, order, payment, saved


async def test_payment_list_detail_timeline_and_tenant_scope(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, order, payment, saved = await confirmed_payment(client, db)
    org_id = str(saved.organization_id)
    application_id = payment["application_id"]
    path = f"/api/v1/organizations/{org_id}/applications/{application_id}/payments"
    listed = await client.get(path, headers=auth(owner))
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [payment["id"]]
    detail = await client.get(f"{path}/{payment['id']}", headers=auth(owner))
    assert detail.status_code == 200
    assert detail.json()["match_method"] == "API_CONFIRM"
    assert [entry["entry_type"] for entry in detail.json()["timeline"]] == [
        "TRANSACTION_DETECTED",
        "TRANSACTION_UNMATCHED",
        "PAYMENT_CONFIRMED",
    ]
    second_app = await client.post(
        f"/api/v1/organizations/{org_id}/applications",
        headers=auth(owner),
        json={"name": "Other application", "environment": "test"},
    )
    assert second_app.status_code == 201
    other_path = (
        f"/api/v1/organizations/{org_id}/applications/"
        f"{second_app.json()['id']}/payments"
    )
    assert (await client.get(other_path, headers=auth(owner))).json() == []
    assert (
        await client.get(f"{other_path}/{payment['id']}", headers=auth(owner))
    ).status_code == 404
    other, _, _ = await register(client)
    assert (await client.get(path, headers=auth(other))).status_code == 403
    assert (await client.get(f"{path}/{payment['id']}", headers=auth(other))).status_code == 403


async def test_ledger_rows_reject_update_delete_and_truncate(
    client: AsyncClient, db: AsyncSession
) -> None:
    _, _, payment, _ = await confirmed_payment(client, db)
    payment_id = UUID(payment["id"])
    original = await db.scalar(
        select(LedgerEntry).where(LedgerEntry.payment_id == payment_id)
    )
    assert original
    for statement in (
        update(LedgerEntry).where(LedgerEntry.id == original.id).values(entry_type="CHANGED"),
        delete(LedgerEntry).where(LedgerEntry.id == original.id),
        text("TRUNCATE ledger_entries"),
    ):
        with pytest.raises(DBAPIError):
            async with db.begin_nested():
                await db.execute(statement)
    assert (
        await db.scalar(
            select(func.count()).select_from(LedgerEntry).where(LedgerEntry.id == original.id)
        )
        == 1
    )
