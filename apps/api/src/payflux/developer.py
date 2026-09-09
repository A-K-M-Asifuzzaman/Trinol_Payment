"""Scoped merchant endpoints and the test-environment transaction simulator."""

import hashlib
from datetime import timedelta
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from payflux.api_keys import ApiKeyActor, require_scope
from payflux.auth import DB, Actor
from payflux.consumption import PaymentOutput
from payflux.matching import CaseOutput, reconcile_transaction
from payflux.models import (
    Application,
    AuditLog,
    Device,
    DeviceReceiver,
    IncomingTransaction,
    Order,
    Payment,
    ReceiverAccount,
    WebhookEndpoint,
    now,
)
from payflux.orders import OrderInput, OrderOutput, persist_order
from payflux.payments import PaymentDetail, payment_detail
from payflux.permissions import require_capability
from payflux.privacy import decrypt, encrypt, phone_fingerprint
from payflux.providers import Provider, normalize_phone
from payflux.schemas import Input
from payflux.tenancy import application, membership
from payflux.transactions import ObservationInput, TransactionOutput, ingest, transaction_output
from payflux.webhooks import (
    WebhookCreated,
    WebhookInput,
    WebhookOutput,
    persist_webhook,
)

router = APIRouter(prefix="/api/v1", tags=["Developer API"])


@router.post("/orders", response_model=OrderOutput, status_code=201)
async def merchant_create_order(
    data: OrderInput,
    key: ApiKeyActor,
    db: DB,
    idempotency_key: Annotated[
        str, Header(min_length=1, max_length=128, pattern=r"^[\x21-\x7e]+$")
    ],
) -> Order:
    require_scope(key, "orders.write")
    return await persist_order(
        db, key.organization_id, key.application_id, data, idempotency_key, None
    )


@router.get("/orders", response_model=list[OrderOutput])
async def merchant_orders(
    key: ApiKeyActor,
    db: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[Order]:
    require_scope(key, "orders.read")
    return list(
        await db.scalars(
            select(Order)
            .where(
                Order.organization_id == key.organization_id,
                Order.application_id == key.application_id,
            )
            .order_by(Order.created_at.desc(), Order.id)
            .limit(limit)
        )
    )


@router.get("/orders/{order_id}", response_model=OrderOutput)
async def merchant_order(order_id: UUID, key: ApiKeyActor, db: DB) -> Order:
    require_scope(key, "orders.read")
    order = await db.scalar(
        select(Order).where(
            Order.id == order_id,
            Order.organization_id == key.organization_id,
            Order.application_id == key.application_id,
        )
    )
    if order is None:
        raise HTTPException(404, "ORDER_NOT_FOUND")
    return order


@router.get("/payments", response_model=list[PaymentOutput])
async def merchant_payments(
    key: ApiKeyActor,
    db: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[Payment]:
    require_scope(key, "payments.read")
    return list(
        await db.scalars(
            select(Payment)
            .where(
                Payment.organization_id == key.organization_id,
                Payment.application_id == key.application_id,
            )
            .order_by(Payment.confirmed_at.desc(), Payment.id)
            .limit(limit)
        )
    )


@router.get("/payments/{payment_id}", response_model=PaymentDetail)
async def merchant_payment(payment_id: UUID, key: ApiKeyActor, db: DB) -> PaymentDetail:
    require_scope(key, "payments.read")
    payment = await db.scalar(
        select(Payment).where(
            Payment.id == payment_id,
            Payment.organization_id == key.organization_id,
            Payment.application_id == key.application_id,
        )
    )
    if payment is None:
        raise HTTPException(404, "PAYMENT_NOT_FOUND")
    return await payment_detail(db, payment)


@router.get("/transactions", response_model=list[TransactionOutput])
async def merchant_transactions(
    key: ApiKeyActor,
    db: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[TransactionOutput]:
    require_scope(key, "transactions.read")
    app = await db.get(Application, key.application_id)
    assert app
    rows = await db.scalars(
        select(IncomingTransaction)
        .where(
            IncomingTransaction.organization_id == key.organization_id,
            IncomingTransaction.environment == app.environment,
        )
        .order_by(IncomingTransaction.created_at.desc(), IncomingTransaction.id)
        .limit(limit)
    )
    return [transaction_output(row) for row in rows]


@router.get("/transactions/{transaction_id}", response_model=TransactionOutput)
async def merchant_transaction(transaction_id: UUID, key: ApiKeyActor, db: DB) -> TransactionOutput:
    require_scope(key, "transactions.read")
    app = await db.get(Application, key.application_id)
    assert app
    transaction = await db.scalar(
        select(IncomingTransaction).where(
            IncomingTransaction.id == transaction_id,
            IncomingTransaction.organization_id == key.organization_id,
            IncomingTransaction.environment == app.environment,
        )
    )
    if transaction is None:
        raise HTTPException(404, "TRANSACTION_NOT_FOUND")
    return transaction_output(transaction)


@router.post("/webhooks", response_model=WebhookCreated, status_code=201)
async def merchant_create_webhook(data: WebhookInput, key: ApiKeyActor, db: DB) -> WebhookCreated:
    require_scope(key, "webhooks.manage")
    return await persist_webhook(db, key.organization_id, key.application_id, data, None)


@router.get("/webhooks", response_model=list[WebhookOutput])
async def merchant_webhooks(key: ApiKeyActor, db: DB) -> list[WebhookEndpoint]:
    require_scope(key, "webhooks.manage")
    return list(
        await db.scalars(
            select(WebhookEndpoint)
            .where(
                WebhookEndpoint.organization_id == key.organization_id,
                WebhookEndpoint.application_id == key.application_id,
            )
            .order_by(WebhookEndpoint.created_at.desc(), WebhookEndpoint.id)
        )
    )


Scenario = Literal[
    "success", "wrong_sender", "underpay", "overpay", "duplicate", "delayed", "unmatched"
]


class SimulationInput(Input):
    order_id: UUID
    scenario: Scenario
    receiver_id: UUID | None = None
    sender: str = Field(default="01812345678", max_length=32)

    @field_validator("sender")
    @classmethod
    def normalized_sender(cls, value: str) -> str:
        return normalize_phone(value)


class SimulationOutput(BaseModel):
    scenario: Scenario
    outcomes: list[str]
    transaction: TransactionOutput
    reconciliation: CaseOutput


async def simulator_device(db: DB, order: Order) -> Device:
    assert order.receiver_id
    device_uuid = uuid5(NAMESPACE_URL, f"payflux:simulator:{order.organization_id}")
    device = await db.scalar(select(Device).where(Device.device_uuid == device_uuid))
    if device is None:
        installation_id = uuid5(NAMESPACE_URL, f"payflux:simulator-install:{order.organization_id}")
        device = Device(
            organization_id=order.organization_id,
            installation_id=installation_id,
            device_uuid=device_uuid,
            public_key="test-simulator-no-signing-key",
            key_fingerprint=hashlib.sha256(str(device_uuid).encode()).hexdigest(),
            label="Developer simulator",
            platform="SIMULATOR",
            model="Built-in",
            app_version="1",
            last_seen_at=now(),
            background_ready=True,
            parser_version="fixture-1",
        )
        db.add(device)
        await db.flush()
    link = await db.get(DeviceReceiver, (order.organization_id, device.id, order.receiver_id))
    if link is None:
        db.add(
            DeviceReceiver(
                organization_id=order.organization_id,
                device_id=device.id,
                receiver_id=order.receiver_id,
            )
        )
        await db.flush()
    return device


@router.post(
    "/organizations/{organization_id}/applications/{application_id}/simulator",
    response_model=SimulationOutput,
)
async def simulate(
    organization_id: UUID,
    application_id: UUID,
    data: SimulationInput,
    user: Actor,
    db: DB,
) -> SimulationOutput:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "api_keys.manage")
    app = await application(db, member, application_id)
    if app.environment != "test":
        raise HTTPException(403, "SIMULATOR_TEST_ONLY")
    order = await db.scalar(
        select(Order).where(
            Order.id == data.order_id,
            Order.organization_id == organization_id,
            Order.application_id == application_id,
        )
    )
    if order is None:
        raise HTTPException(404, "ORDER_NOT_FOUND")
    if order.status == "CREATED":
        if data.receiver_id is None:
            raise HTTPException(422, "SIMULATOR_RECEIVER_REQUIRED")
        receiver = await db.scalar(
            select(ReceiverAccount).where(
                ReceiverAccount.id == data.receiver_id,
                ReceiverAccount.organization_id == organization_id,
                ReceiverAccount.environment == "test",
                ReceiverAccount.status != "DISABLED",
            )
        )
        if receiver is None or (
            order.preferred_provider and order.preferred_provider != receiver.provider
        ):
            raise HTTPException(404, "RECEIVER_NOT_FOUND")
        sender = data.sender
        order.receiver_id = receiver.id
        order.sender_encrypted = encrypt(sender)
        order.sender_hash = phone_fingerprint(sender)
        order.status = "AWAITING_PAYMENT"
    elif order.status != "AWAITING_PAYMENT":
        raise HTTPException(409, "ORDER_NOT_READY")
    if not order.receiver_id or not order.sender_encrypted:
        raise HTTPException(409, "ORDER_NOT_READY")
    receiver = await db.get(ReceiverAccount, order.receiver_id)
    assert receiver
    sender = decrypt(order.sender_encrypted)
    amount = order.amount_minor
    payment_reference = order.payment_reference
    occurred_at = now()
    if data.scenario == "wrong_sender":
        sender = "8801912345678" if sender != "8801912345678" else "8801812345678"
    elif data.scenario == "underpay":
        amount = max(1, amount - 100)
    elif data.scenario == "overpay":
        amount += 100
    elif data.scenario == "delayed":
        occurred_at = order.created_at - timedelta(minutes=3)
    elif data.scenario == "unmatched":
        sender = "8801912345678" if sender != "8801912345678" else "8801812345678"
        amount += 731
        payment_reference = uuid4().hex.upper()
    event_id = uuid4()
    provider_transaction_id = "SIM" + uuid4().hex[:20].upper()
    observation = ObservationInput(
        event_id=event_id,
        receiver_id=receiver.id,
        provider=Provider(receiver.provider),
        sender=sender,
        amount_minor=amount,
        provider_transaction_id=provider_transaction_id,
        payment_reference=payment_reference,
        occurred_at=occurred_at,
        source_hash=hashlib.sha256(str(event_id).encode()).hexdigest(),
        parser_version="fixture-1",
        confidence=100,
        source="SIMULATOR",
    )
    device = await simulator_device(db, order)
    transaction, outcome = await ingest(db, device, observation)
    case = await reconcile_transaction(db, transaction)
    outcomes = [outcome]
    if data.scenario == "duplicate":
        transaction, repeated = await ingest(db, device, observation)
        outcomes.append(repeated)
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action=f"simulator.{data.scenario}",
            resource_id=transaction.id,
        )
    )
    await db.commit()
    return SimulationOutput(
        scenario=data.scenario,
        outcomes=outcomes,
        transaction=transaction_output(transaction),
        reconciliation=CaseOutput.model_validate(case),
    )
