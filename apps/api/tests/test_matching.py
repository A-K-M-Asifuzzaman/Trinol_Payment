from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from payflux.models import (
    DeviceReceiver,
    IncomingTransaction,
    LedgerEntry,
    Order,
    Payment,
    ReconciliationCase,
    now,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from test_auth import auth, register
from test_checkout_devices import setup, signed_heartbeat
from test_ingestion import observation, send


async def waiting_order(
    client: AsyncClient,
    owner: dict[str, str],
    path: str,
    *,
    amount: int = 50000,
    sender: str = "01812345678",
    reference: str = "MATCH-1",
) -> dict[str, object]:
    response = await client.post(
        path,
        headers={**auth(owner), "Idempotency-Key": str(uuid4())},
        json={"amount_minor": amount, "payment_reference": reference},
    )
    assert response.status_code == 201, response.text
    order = response.json()
    checkout = f"/api/v1/checkout/{order['public_id']}"
    session = await client.post(checkout + "/sessions")
    selected = await client.post(
        checkout + "/sender",
        headers={"X-Checkout-Session": session.json()["token"]},
        json={"provider": "BKASH", "sender": sender},
    )
    assert selected.status_code == 200, selected.text
    return order


async def matching_setup(
    client: AsyncClient, db: AsyncSession
) -> tuple[dict[str, str], str, object, str, str, str]:
    owner, org, key, device, path, _ = await setup(client)
    body, headers = signed_heartbeat(key, device)
    assert (
        await client.post("/api/v1/devices/heartbeat", content=body, headers=headers)
    ).status_code == 200
    receiver = await db.scalar(
        select(DeviceReceiver.receiver_id).where(DeviceReceiver.device_id == UUID(device))
    )
    assert receiver
    return owner, org, key, device, path, str(receiver)


async def test_exact_evidence_auto_matches_once(client: AsyncClient, db: AsyncSession) -> None:
    owner, _, key, device, path, receiver = await matching_setup(client, db)
    order = await waiting_order(client, owner, path)
    event = observation(receiver)
    event["payment_reference"] = "MATCH-1"
    result = await send(client, key, device, event)
    assert result.status_code == 200, result.text
    assert result.json()["transaction"]["status"] == "CONSUMED"
    saved_order = await db.get(Order, UUID(str(order["id"])))
    case = await db.scalar(select(ReconciliationCase))
    assert saved_order and saved_order.status == "CONFIRMED"
    assert case and case.decision == "AUTO_MATCH" and case.status == "RESOLVED"
    assert await db.scalar(select(func.count()).select_from(Payment)) == 1


@pytest.mark.parametrize(
    ("order_amount", "order_sender"),
    [(40000, "01812345678"), (50000, "01912345678")],
)
async def test_contradictory_amount_or_sender_requires_review(
    client: AsyncClient,
    db: AsyncSession,
    order_amount: int,
    order_sender: str,
) -> None:
    owner, _, key, device, path, receiver = await matching_setup(client, db)
    await waiting_order(
        client,
        owner,
        path,
        amount=order_amount,
        sender=order_sender,
        reference="CONFLICT-1",
    )
    event = observation(receiver)
    event["payment_reference"] = "CONFLICT-1"
    result = await send(client, key, device, event)
    assert result.json()["transaction"]["status"] == "REVIEW"
    case = await db.scalar(select(ReconciliationCase))
    assert case and case.decision == "MANUAL_REVIEW"
    assert case.reason_codes == ["CONTRADICTORY_EVIDENCE"]
    assert await db.scalar(select(func.count()).select_from(Payment)) == 0


async def test_ambiguous_manual_match_and_reversal_are_audited(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner, org, key, device, path, receiver = await matching_setup(client, db)
    orders = [
        await waiting_order(client, owner, path, reference="AMBIG-1") for _ in range(2)
    ]
    event = observation(receiver)
    event["payment_reference"] = "AMBIG-1"
    result = await send(client, key, device, event)
    transaction_id = UUID(result.json()["transaction"]["id"])
    case = await db.scalar(select(ReconciliationCase))
    assert case and case.reason_codes == ["MULTIPLE_CANDIDATES"]
    assert len(case.candidate_order_ids) == 2
    other, _, _ = await register(client)
    base = f"/api/v1/organizations/{org}/reconciliation"
    assert (await client.get(base, headers=auth(other))).status_code == 403
    matched = await client.post(
        f"{base}/{case.id}/match",
        headers=auth(owner),
        json={"order_id": orders[0]["id"], "note": "Bank statement checked"},
    )
    assert matched.status_code == 200, matched.text
    payment = await db.scalar(select(Payment).where(Payment.transaction_id == transaction_id))
    assert payment and payment.status == "CONFIRMED"
    reversed_payment = await client.post(
        f"/api/v1/organizations/{org}/payments/{payment.id}/reverse",
        headers=auth(owner),
        json={"note": "Selected the wrong order"},
    )
    assert reversed_payment.status_code == 200, reversed_payment.text
    await db.refresh(payment)
    transaction = await db.get(IncomingTransaction, transaction_id)
    selected_order = await db.get(Order, UUID(str(orders[0]["id"])))
    assert payment.status == "REVERSED"
    assert transaction and transaction.status == "REJECTED"
    assert selected_order and selected_order.status == "AWAITING_PAYMENT"
    entries = set(await db.scalars(select(LedgerEntry.entry_type)))
    assert {"MANUAL_MATCH", "MATCH_REVERSED"}.issubset(entries)


async def test_unmatched_and_late_transactions_remain_visible(
    client: AsyncClient, db: AsyncSession
) -> None:
    _, _, key, device, _, receiver = await matching_setup(client, db)
    unmatched = observation(receiver)
    unmatched["amount_minor"] = 77700
    first = await send(client, key, device, unmatched)
    assert first.json()["transaction"]["status"] == "AVAILABLE"
    first_case = await db.scalar(
        select(ReconciliationCase).where(
            ReconciliationCase.transaction_id == UUID(first.json()["transaction"]["id"])
        )
    )
    assert first_case and first_case.decision == "NO_MATCH"
    late = observation(receiver)
    late.update(
        event_id=str(uuid4()),
        source_hash="a" * 64,
        provider_transaction_id="LATE-1",
        occurred_at=(now() - timedelta(days=8)).isoformat(),
    )
    second = await send(client, key, device, late)
    assert second.json()["transaction"]["status"] == "REVIEW"
    late_case = await db.scalar(
        select(ReconciliationCase).where(
            ReconciliationCase.transaction_id == UUID(second.json()["transaction"]["id"])
        )
    )
    assert late_case and "LATE_OBSERVATION" in late_case.reason_codes
