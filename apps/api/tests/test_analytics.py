from datetime import UTC, datetime, timedelta
from uuid import uuid4

from httpx import AsyncClient
from payflux.analytics import heartbeat_coverage
from payflux.models import Device, DeviceHeartbeat, now
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth, register
from test_payments import confirmed_payment


async def test_analytics_and_finance_export_are_tenant_and_environment_scoped(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, _, _, payment = await confirmed_payment(client, db)
    base = f"/api/v1/organizations/{payment.organization_id}/analytics"
    response = await client.get(base, headers=auth(owner))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["confirmed_amount_minor"] == 50000
    assert data["confirmed_payments"] == 1
    assert data["confirmation_rate"] == 1
    assert data["provider_distribution"] == [
        {"provider": "BKASH", "amount_minor": 50000, "count": 1}
    ]
    assert len(data["receiver_distribution"]) == 1
    assert 0 < data["device_uptime_rate"] <= 1

    exported = await client.get(base + "/payments.csv", headers=auth(owner))
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/csv")
    assert str(payment.id) in exported.text
    assert "payment_id,application_id,order_id,transaction_id" in exported.text
    assert "01812345678" not in exported.text and "sender" not in exported.text

    live = await client.get(base + "?environment=live", headers=auth(owner))
    assert live.status_code == 200 and live.json()["confirmed_payments"] == 0
    other, _, _ = await register(client)
    assert (await client.get(base, headers=auth(other))).status_code == 403

    invalid = await client.get(
        base,
        headers=auth(owner),
        params={"from": now().isoformat(), "to": (now() - timedelta(days=1)).isoformat()},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_DATE_RANGE"


def test_heartbeat_coverage_does_not_double_count_overlaps() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    device_id = uuid4()
    device = Device(id=device_id, created_at=start)
    heartbeats = [
        DeviceHeartbeat(device_id=device_id, created_at=start, background_ready=True),
        DeviceHeartbeat(
            device_id=device_id,
            created_at=start + timedelta(seconds=60),
            background_ready=True,
        ),
    ]
    assert heartbeat_coverage([device], heartbeats, start, start + timedelta(seconds=180)) == 180
