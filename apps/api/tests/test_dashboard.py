from datetime import timedelta

from httpx import AsyncClient
from payflux.models import Device, IncomingTransaction, ReconciliationCase, now
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth, register
from test_payments import confirmed_payment


async def test_dashboard_aggregates_only_the_requested_tenant_and_environment(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, _, _, payment = await confirmed_payment(client, db)
    path = f"/api/v1/organizations/{payment.organization_id}/dashboard"
    result = await client.get(path, headers=auth(owner))
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["confirmed_amount_minor"] == 50000
    assert data["confirmed_payments"] == 1
    assert data["unmatched_amount_minor"] == 0
    assert sum(day["amount_minor"] for day in data["daily_volume"]) == 50000
    assert data["provider_split"] == [{"provider": "BKASH", "amount_minor": 50000, "count": 1}]
    assert data["recent_transactions"][0]["sender_masked"] == "01*****5678"
    assert "sender_encrypted" not in result.text
    assert len(data["daily_volume"]) == 7
    assert data["latest_payment"]["id"] == str(payment.id)
    assert {stage["stage"] for stage in data["latest_payment"]["stages"]} >= {
        "Order created",
        "Checkout started",
        "Transaction detected",
        "Payment confirmed",
        "Webhook created",
    }

    transaction = await db.scalar(
        select(IncomingTransaction).where(IncomingTransaction.id == payment.transaction_id)
    )
    case = await db.scalar(
        select(ReconciliationCase).where(
            ReconciliationCase.transaction_id == payment.transaction_id
        )
    )
    assert transaction and case
    transaction.environment = "live"
    case.status = "OPEN"
    case.decision = "NO_MATCH"
    await db.flush()
    live = await client.get(path + "?environment=live", headers=auth(owner))
    assert live.json()["unmatched_amount_minor"] == 50000
    assert live.json()["confirmed_payments"] == 0

    device = await db.scalar(
        select(Device).where(Device.organization_id == payment.organization_id)
    )
    assert device
    device.last_seen_at = now() - timedelta(minutes=10)
    await db.flush()
    offline = await client.get(path, headers=auth(owner))
    assert offline.json()["devices"][0]["online"] is False
    other, _, _ = await register(client)
    assert (await client.get(path, headers=auth(other))).status_code == 403
