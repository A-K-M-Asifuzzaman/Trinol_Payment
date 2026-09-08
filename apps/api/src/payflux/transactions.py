"""Canonical normalization shared by signed device observations and test adapters."""

from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from payflux.auth import DB, Actor, digest
from payflux.devices import authenticate_device, device_limit
from payflux.models import (
    AuditLog,
    Device,
    DeviceReceiver,
    IncomingTransaction,
    LedgerEntry,
    Organization,
    ReceiverAccount,
    RiskEvent,
    TransactionObservation,
    now,
)
from payflux.permissions import require_capability
from payflux.privacy import encrypt, phone_fingerprint
from payflux.providers import Provider, normalize_phone
from payflux.schemas import Input
from payflux.tenancy import application as scoped_application
from payflux.tenancy import membership

router = APIRouter(prefix="/api/v1", tags=["Transactions"])


class ObservationInput(Input):
    event_id: UUID
    receiver_id: UUID
    provider: Provider
    sender: str = Field(max_length=32)
    amount_minor: int = Field(strict=True, gt=0, le=1000000000000)
    currency: Literal["BDT"] = "BDT"
    provider_transaction_id: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9-]+$"
    )
    payment_reference: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9-]+$"
    )
    occurred_at: AwareDatetime
    source_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    parser_version: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")
    confidence: int = Field(strict=True, ge=0, le=100)
    source: Literal["DEVICE_EVENT", "SIMULATOR"]

    @field_validator("sender")
    @classmethod
    def phone(cls, value: str) -> str:
        return normalize_phone(value)

    @field_validator("provider_transaction_id", "payment_reference")
    @classmethod
    def reference(cls, value: str | None) -> str | None:
        return value.upper() if value else None


class TransactionOutput(Input):
    id: UUID
    receiver_id: UUID
    environment: str
    provider: str
    amount_minor: int
    currency: str
    sender_masked: str
    provider_transaction_id: str | None
    payment_reference: str | None
    occurred_at: datetime
    detected_at: datetime
    source: str
    status: str
    reason_codes: list[str]


class TransactionLookup(Input):
    transaction_id: UUID | None = None
    provider_transaction_id: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9-]+$"
    )
    payment_reference: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9-]+$"
    )
    expected_amount_minor: int = Field(strict=True, gt=0, le=1000000000000)
    provider: Provider | None = None
    receiver_id: UUID | None = None
    expected_sender: str | None = Field(default=None, max_length=32)

    @field_validator("provider_transaction_id", "payment_reference")
    @classmethod
    def normalize_lookup(cls, value: str | None) -> str | None:
        return value.upper() if value else None

    @field_validator("expected_sender")
    @classmethod
    def normalize_sender(cls, value: str | None) -> str | None:
        return normalize_phone(value) if value else None


def transaction_output(row: IncomingTransaction) -> TransactionOutput:
    return TransactionOutput(
        id=row.id,
        receiver_id=row.receiver_id,
        environment=row.environment,
        provider=row.provider,
        amount_minor=row.amount_minor,
        currency=row.currency,
        sender_masked=f"01*****{row.sender_last4}",
        provider_transaction_id=row.provider_transaction_id,
        payment_reference=row.payment_reference,
        occurred_at=row.occurred_at,
        detected_at=row.created_at,
        source=row.source,
        status=row.status,
        reason_codes=row.reason_codes,
    )


async def lookup_transaction(
    db: AsyncSession, organization_id: UUID, environment: str, data: TransactionLookup
) -> IncomingTransaction:
    selectors = [
        data.transaction_id is not None,
        data.provider_transaction_id is not None,
        data.payment_reference is not None,
    ]
    if sum(selectors) != 1:
        raise HTTPException(422, "TRANSACTION_SELECTOR_INVALID")
    query = select(IncomingTransaction).where(
        IncomingTransaction.organization_id == organization_id,
        IncomingTransaction.environment == environment,
    )
    if data.transaction_id:
        query = query.where(IncomingTransaction.id == data.transaction_id)
    elif data.provider_transaction_id:
        query = query.where(
            IncomingTransaction.provider_transaction_id == data.provider_transaction_id
        )
    else:
        query = query.where(IncomingTransaction.payment_reference == data.payment_reference)
    if data.provider:
        query = query.where(IncomingTransaction.provider == data.provider)
    if data.receiver_id:
        query = query.where(IncomingTransaction.receiver_id == data.receiver_id)
    if data.expected_sender:
        query = query.where(
            IncomingTransaction.sender_hash == phone_fingerprint(data.expected_sender)
        )
    rows = list(await db.scalars(query.order_by(IncomingTransaction.created_at).limit(2)))
    if not rows:
        raise HTTPException(404, "TRANSACTION_NOT_FOUND")
    if len(rows) > 1:
        raise HTTPException(409, "TRANSACTION_AMBIGUOUS")
    if rows[0].amount_minor != data.expected_amount_minor:
        raise HTTPException(409, "AMOUNT_MISMATCH")
    return rows[0]


async def ingest(
    db: AsyncSession, device: Device, data: ObservationInput
) -> tuple[IncomingTransaction, str]:
    # ponytail: per-organization ingestion lock; use provider-ID advisory locks at higher volume.
    await db.scalar(
        select(Organization).where(Organization.id == device.organization_id).with_for_update()
    )
    receiver = await db.scalar(
        select(ReceiverAccount)
        .join(
            DeviceReceiver,
            (DeviceReceiver.receiver_id == ReceiverAccount.id)
            & (DeviceReceiver.organization_id == ReceiverAccount.organization_id),
        )
        .where(
            ReceiverAccount.organization_id == device.organization_id,
            ReceiverAccount.id == data.receiver_id,
            DeviceReceiver.device_id == device.id,
            ReceiverAccount.provider == data.provider,
        )
    )
    if receiver is None:
        raise HTTPException(403, "RECEIVER_FORBIDDEN")
    # No real provider adapter has been validated. Keep all live observations gated.
    if receiver.environment == "live":
        raise HTTPException(403, "FEATURE_DISABLED")
    request_hash = digest(data.model_dump_json())
    prior = await db.scalar(
        select(TransactionObservation).where(
            TransactionObservation.device_id == device.id,
            TransactionObservation.event_id == data.event_id,
        )
    )
    if prior:
        if prior.request_hash != request_hash:
            raise HTTPException(409, "IDEMPOTENCY_CONFLICT")
        transaction = await db.get(IncomingTransaction, prior.transaction_id)
        assert transaction
        return transaction, "DUPLICATE"
    selectors = [
        (IncomingTransaction.receiver_id == receiver.id)
        & (IncomingTransaction.source_hash == data.source_hash)
    ]
    if data.provider_transaction_id:
        selectors.append(
            (IncomingTransaction.provider == data.provider)
            & (IncomingTransaction.provider_transaction_id == data.provider_transaction_id)
        )
    candidates = list(
        await db.scalars(
            select(IncomingTransaction)
            .where(
                IncomingTransaction.organization_id == device.organization_id,
                IncomingTransaction.environment == receiver.environment,
                or_(*selectors),
            )
            .order_by(IncomingTransaction.created_at)
            .with_for_update()
        )
    )
    sender_hash = phone_fingerprint(data.sender)
    if candidates:
        transaction = candidates[0]
        conflict = len(candidates) > 1 or any(
            (
                transaction.receiver_id != receiver.id,
                transaction.provider != data.provider,
                transaction.amount_minor != data.amount_minor,
                transaction.sender_hash != sender_hash,
                transaction.payment_reference != data.payment_reference,
                transaction.provider_transaction_id != data.provider_transaction_id,
                abs((transaction.occurred_at - data.occurred_at).total_seconds()) > 120,
            )
        )
        outcome = "DUPLICATE_CONFLICT" if conflict else "DUPLICATE"
        for candidate in candidates:
            if conflict:
                if candidate.status == "AVAILABLE":
                    candidate.status = "REVIEW"
                candidate.reason_codes = sorted(set(candidate.reason_codes + [outcome]))
                db.add(
                    RiskEvent(
                        organization_id=device.organization_id,
                        transaction_id=candidate.id,
                        code=outcome,
                    )
                )
    else:
        reasons = []
        if data.confidence < 95 or data.parser_version != "fixture-1":
            reasons.append("PARSER_UNCERTAIN")
        if not data.provider_transaction_id:
            reasons.append("MISSING_PROVIDER_ID")
            possible = await db.scalar(
                select(IncomingTransaction.id)
                .where(
                    IncomingTransaction.organization_id == device.organization_id,
                    IncomingTransaction.receiver_id == receiver.id,
                    IncomingTransaction.provider == data.provider,
                    IncomingTransaction.sender_hash == sender_hash,
                    IncomingTransaction.amount_minor == data.amount_minor,
                    IncomingTransaction.occurred_at >= data.occurred_at - timedelta(minutes=2),
                    IncomingTransaction.occurred_at <= data.occurred_at + timedelta(minutes=2),
                )
                .limit(1)
            )
            # Preserve both observations when weak evidence cannot prove identity.
            if possible:
                reasons.append("POSSIBLE_DUPLICATE")
        if data.occurred_at > now() + timedelta(minutes=5):
            reasons.append("FUTURE_TIMESTAMP")
        if data.occurred_at < now() - timedelta(days=7):
            reasons.append("LATE_OBSERVATION")
        if receiver.status == "DISABLED":
            reasons.append("RECEIVER_DISABLED")
        transaction = IncomingTransaction(
            organization_id=device.organization_id,
            receiver_id=receiver.id,
            environment=receiver.environment,
            provider=data.provider,
            sender_encrypted=encrypt(data.sender),
            sender_hash=sender_hash,
            sender_last4=data.sender[-4:],
            amount_minor=data.amount_minor,
            currency=data.currency,
            provider_transaction_id=data.provider_transaction_id,
            payment_reference=data.payment_reference,
            occurred_at=data.occurred_at,
            source=data.source,
            source_hash=data.source_hash,
            parser_version=data.parser_version,
            confidence=data.confidence,
            status="REVIEW" if reasons else "AVAILABLE",
            reason_codes=reasons,
        )
        db.add(transaction)
        await db.flush()
        db.add(
            LedgerEntry(
                organization_id=device.organization_id,
                transaction_id=transaction.id,
                entry_type="TRANSACTION_DETECTED",
                payload={"source": data.source, "provider": data.provider},
            )
        )
        for reason in reasons:
            db.add(
                RiskEvent(
                    organization_id=device.organization_id,
                    transaction_id=transaction.id,
                    code=reason,
                )
            )
        outcome = "DETECTED"
    db.add(
        TransactionObservation(
            organization_id=device.organization_id,
            transaction_id=transaction.id,
            device_id=device.id,
            event_id=data.event_id,
            request_hash=request_hash,
            normalized_encrypted=encrypt(data.model_dump_json()),
            outcome=outcome,
        )
    )
    db.add(
        AuditLog(
            organization_id=device.organization_id,
            action=f"transaction.{outcome.lower()}",
            resource_id=transaction.id,
        )
    )
    await db.flush()
    return transaction, outcome


@router.post("/devices/events", dependencies=[Depends(device_limit)])
async def device_event(
    data: ObservationInput, device: Annotated[Device, Depends(authenticate_device)], db: DB
) -> dict[str, object]:
    transaction, outcome = await ingest(db, device, data)
    if outcome == "DETECTED":
        from payflux.matching import reconcile_transaction

        await reconcile_transaction(db, transaction)
    await db.commit()
    return {"transaction": transaction_output(transaction), "outcome": outcome}


@router.get("/organizations/{organization_id}/transactions", response_model=list[TransactionOutput])
async def transactions(
    organization_id: UUID,
    user: Actor,
    db: DB,
    environment: Literal["test", "live"] = "test",
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
) -> list[TransactionOutput]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "payments.read")
    rows = await db.scalars(
        select(IncomingTransaction)
        .where(
            IncomingTransaction.organization_id == organization_id,
            IncomingTransaction.environment == environment,
        )
        .order_by(IncomingTransaction.created_at.desc(), IncomingTransaction.id)
        .offset(offset)
        .limit(limit)
    )
    return [transaction_output(row) for row in rows]


@router.post(
    "/organizations/{organization_id}/applications/{application_id}/transactions/lookup",
    response_model=TransactionOutput,
)
async def lookup(
    organization_id: UUID,
    application_id: UUID,
    data: TransactionLookup,
    user: Actor,
    db: DB,
) -> TransactionOutput:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "payments.read")
    app = await scoped_application(db, member, application_id)
    return transaction_output(await lookup_transaction(db, organization_id, app.environment, data))


@router.get(
    "/organizations/{organization_id}/transactions/{transaction_id}",
    response_model=TransactionOutput,
)
async def get_transaction(
    organization_id: UUID, transaction_id: UUID, user: Actor, db: DB
) -> TransactionOutput:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "payments.read")
    row = await db.scalar(
        select(IncomingTransaction).where(
            IncomingTransaction.organization_id == organization_id,
            IncomingTransaction.id == transaction_id,
        )
    )
    if row is None:
        raise HTTPException(404, "TRANSACTION_NOT_FOUND")
    return transaction_output(row)
