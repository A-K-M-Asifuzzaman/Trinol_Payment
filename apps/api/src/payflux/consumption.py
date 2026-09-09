import secrets
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from payflux.api_keys import ApiKeyActor, require_scope
from payflux.auth import DB, digest
from payflux.config import settings
from payflux.models import (
    ApiKey,
    Application,
    AuditLog,
    IncomingTransaction,
    LedgerEntry,
    Order,
    OutboxEvent,
    Payment,
    PaymentMatch,
    ReconciliationCase,
    TransactionReservation,
    UsageEvent,
    now,
)
from payflux.schemas import Input
from payflux.transactions import (
    TransactionLookup,
    TransactionOutput,
    lookup_transaction,
    transaction_output,
)

router = APIRouter(prefix="/api/v1/transactions", tags=["Transaction verification"])


class VerificationOutput(BaseModel):
    reservation_id: UUID
    reservation_token: str
    expires_at: datetime
    transaction: TransactionOutput


class ConfirmInput(Input):
    transaction_id: UUID
    expected_amount_minor: int = Field(strict=True, gt=0, le=1000000000000)
    reservation_id: UUID
    reservation_token: str = Field(min_length=32, max_length=128)
    order_id: UUID | None = None


class PaymentOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    application_id: UUID
    transaction_id: UUID
    order_id: UUID | None
    amount_minor: int
    currency: str
    provider: str
    status: str
    confirmed_at: datetime


async def app_environment(db: AsyncSession, key: ApiKey) -> str:
    environment = await db.scalar(
        select(Application.environment).where(
            Application.id == key.application_id,
            Application.organization_id == key.organization_id,
        )
    )
    if environment is None:
        raise HTTPException(401, "API_KEY_INVALID")
    return environment


async def expire_reservation(
    db: AsyncSession, transaction: IncomingTransaction
) -> TransactionReservation | None:
    reservation = await db.scalar(
        select(TransactionReservation)
        .where(
            TransactionReservation.transaction_id == transaction.id,
            TransactionReservation.status == "ACTIVE",
        )
        .with_for_update()
    )
    if reservation and reservation.expires_at <= now():
        reservation.status = "EXPIRED"
        if transaction.status == "RESERVED":
            transaction.status = "AVAILABLE"
        return None
    return reservation


async def reserve_transaction(
    db: AsyncSession,
    organization_id: UUID,
    application_id: UUID,
    transaction_id: UUID,
    request_id: str,
    *,
    allow_review: bool = False,
) -> tuple[TransactionReservation, str, IncomingTransaction]:
    transaction = await db.scalar(
        select(IncomingTransaction)
        .where(
            IncomingTransaction.id == transaction_id,
            IncomingTransaction.organization_id == organization_id,
        )
        .with_for_update()
    )
    if transaction is None:
        raise HTTPException(404, "TRANSACTION_NOT_FOUND")
    active = await expire_reservation(db, transaction)
    if transaction.status == "CONSUMED":
        raise HTTPException(409, "TRANSACTION_ALREADY_CONSUMED")
    if active or transaction.status == "RESERVED":
        raise HTTPException(409, "TRANSACTION_RESERVED")
    if transaction.status != "AVAILABLE" and not (allow_review and transaction.status == "REVIEW"):
        raise HTTPException(409, "TRANSACTION_NOT_AVAILABLE")
    token = secrets.token_urlsafe(48)
    reservation = TransactionReservation(
        organization_id=organization_id,
        application_id=application_id,
        transaction_id=transaction.id,
        token_hash=digest(token),
        expires_at=now() + timedelta(seconds=settings.reservation_ttl_seconds),
        request_id=request_id,
    )
    transaction.status = "RESERVED"
    db.add(reservation)
    await db.flush()
    return reservation, token, transaction


@router.post("/verify", response_model=VerificationOutput, status_code=201)
async def verify_transaction(
    data: TransactionLookup, request: Request, key: ApiKeyActor, db: DB
) -> VerificationOutput:
    require_scope(key, "transactions.read")
    environment = await app_environment(db, key)
    found = await lookup_transaction(db, key.organization_id, environment, data)
    reservation, token, transaction = await reserve_transaction(
        db,
        key.organization_id,
        key.application_id,
        found.id,
        request.state.request_id,
    )
    db.add_all(
        [
            UsageEvent(
                organization_id=key.organization_id,
                application_id=key.application_id,
                event_type="transaction.verified",
                resource_id=transaction.id,
            ),
            AuditLog(
                organization_id=key.organization_id,
                action="transaction.reserved",
                resource_id=transaction.id,
            ),
        ]
    )
    await db.commit()
    return VerificationOutput(
        reservation_id=reservation.id,
        reservation_token=token,
        expires_at=reservation.expires_at,
        transaction=transaction_output(transaction),
    )


async def consume_transaction(
    db: AsyncSession,
    organization_id: UUID,
    application_id: UUID,
    data: ConfirmInput,
    method: str = "API_CONFIRM",
    *,
    allow_order_mismatch: bool = False,
) -> Payment:
    reservation_hint = await db.scalar(
        select(TransactionReservation).where(TransactionReservation.id == data.reservation_id)
    )
    if reservation_hint is None:
        raise HTTPException(409, "RESERVATION_MISMATCH")
    transaction = await db.scalar(
        select(IncomingTransaction)
        .where(
            IncomingTransaction.id == reservation_hint.transaction_id,
            IncomingTransaction.organization_id == organization_id,
        )
        .with_for_update()
    )
    reservation = await db.scalar(
        select(TransactionReservation)
        .where(TransactionReservation.id == data.reservation_id)
        .with_for_update()
    )
    if (
        transaction is None
        or reservation is None
        or reservation.organization_id != organization_id
        or reservation.application_id != application_id
        or reservation.transaction_id != data.transaction_id
        or reservation.token_hash != digest(data.reservation_token)
    ):
        raise HTTPException(409, "RESERVATION_MISMATCH")
    if reservation.status == "CONFIRMED" or transaction.status == "CONSUMED":
        raise HTTPException(409, "TRANSACTION_ALREADY_CONSUMED")
    if reservation.status != "ACTIVE":
        raise HTTPException(409, "RESERVATION_MISMATCH")
    if reservation.expires_at <= now():
        reservation.status = "EXPIRED"
        if transaction.status == "RESERVED":
            transaction.status = "AVAILABLE"
        await db.commit()
        raise HTTPException(409, "RESERVATION_EXPIRED")
    if transaction.amount_minor != data.expected_amount_minor:
        raise HTTPException(409, "AMOUNT_MISMATCH")
    if transaction.status != "RESERVED":
        raise HTTPException(409, "TRANSACTION_NOT_AVAILABLE")
    order = None
    if data.order_id:
        order = await db.scalar(
            select(Order)
            .where(
                Order.id == data.order_id,
                Order.organization_id == organization_id,
                Order.application_id == application_id,
            )
            .with_for_update()
        )
        if order is None:
            raise HTTPException(404, "ORDER_NOT_FOUND")
        if order.status == "CONFIRMED":
            raise HTTPException(409, "ORDER_ALREADY_CONFIRMED")
        if order.expires_at <= now() and method != "MANUAL_MATCH":
            raise HTTPException(409, "ORDER_EXPIRED")
        allowed_states = (
            {"AWAITING_PAYMENT", "VERIFYING", "MANUAL_REVIEW"}
            if method != "API_CONFIRM"
            else {"AWAITING_PAYMENT"}
        )
        if order.status not in allowed_states:
            raise HTTPException(409, "ORDER_STATE_CONFLICT")
        if (
            order.amount_minor != transaction.amount_minor
            or order.receiver_id != transaction.receiver_id
            or order.sender_hash != transaction.sender_hash
            or (order.preferred_provider and order.preferred_provider != transaction.provider)
            or (
                order.payment_reference and order.payment_reference != transaction.payment_reference
            )
        ) and not allow_order_mismatch:
            raise HTTPException(409, "TRANSACTION_ORDER_MISMATCH")
    payment = Payment(
        id=uuid4(),
        organization_id=organization_id,
        application_id=application_id,
        transaction_id=transaction.id,
        order_id=order.id if order else None,
        amount_minor=transaction.amount_minor,
        currency=transaction.currency,
        provider=transaction.provider,
    )
    event_id = uuid4()
    sender_masked = f"01*****{transaction.sender_last4}"
    db.add(payment)
    await db.flush()
    db.add_all(
        [
            PaymentMatch(
                organization_id=organization_id,
                payment_id=payment.id,
                transaction_id=transaction.id,
                order_id=order.id if order else None,
                method=method,
                reason_codes=(
                    ["MANUAL_REVIEW_APPROVED"]
                    if method == "MANUAL_MATCH"
                    else ["RESERVATION_VALID", "EXACT_AMOUNT"]
                ),
            ),
            LedgerEntry(
                organization_id=organization_id,
                payment_id=payment.id,
                order_id=order.id if order else None,
                transaction_id=transaction.id,
                entry_type="PAYMENT_CONFIRMED",
                payload={
                    "amount_minor": transaction.amount_minor,
                    "currency": transaction.currency,
                },
            ),
            OutboxEvent(
                id=event_id,
                organization_id=organization_id,
                application_id=application_id,
                event_type="payment.confirmed",
                aggregate_type="payment",
                aggregate_id=payment.id,
                payload={
                    "event_id": str(event_id),
                    "event_type": "payment.confirmed",
                    "event_version": "1",
                    "api_version": "v1",
                    "occurred_at": now().isoformat(),
                    "payment": {
                        "id": str(payment.id),
                        "order_id": str(order.id) if order else None,
                        "transaction_id": str(transaction.id),
                        "provider": transaction.provider,
                        "amount_minor": transaction.amount_minor,
                        "currency": transaction.currency,
                        "sender_masked": sender_masked,
                        "provider_transaction_id": transaction.provider_transaction_id,
                        "payment_reference": transaction.payment_reference,
                        "confirmation_source": transaction.source,
                        "status": "CONFIRMED",
                    },
                },
            ),
            UsageEvent(
                organization_id=organization_id,
                application_id=application_id,
                event_type="transaction.consumed",
                resource_id=transaction.id,
            ),
            AuditLog(
                organization_id=organization_id,
                action="payment.confirmed",
                resource_id=payment.id,
            ),
        ]
    )
    transaction.status = "CONSUMED"
    reservation.status = "CONFIRMED"
    reservation.confirmed_at = now()
    if order:
        order.status = "CONFIRMED"
    case = await db.scalar(
        select(ReconciliationCase).where(
            ReconciliationCase.transaction_id == transaction.id,
            ReconciliationCase.status == "OPEN",
        )
    )
    if case:
        case.application_id = application_id
        case.order_id = order.id if order else None
        case.payment_id = payment.id
        case.status = "RESOLVED"
        case.reason_codes = case.reason_codes + [f"{method}_CONFIRMED"]
        case.resolved_at = now()
    if method == "MANUAL_MATCH":
        db.add(
            LedgerEntry(
                organization_id=organization_id,
                payment_id=payment.id,
                order_id=order.id if order else None,
                transaction_id=transaction.id,
                entry_type="MANUAL_MATCH",
                payload={},
            )
        )
    await db.flush()
    return payment


@router.post("/confirm", response_model=PaymentOutput)
async def confirm_transaction(data: ConfirmInput, key: ApiKeyActor, db: DB) -> Payment:
    require_scope(key, "orders.write")
    payment = await consume_transaction(db, key.organization_id, key.application_id, data)
    await db.commit()
    return payment
