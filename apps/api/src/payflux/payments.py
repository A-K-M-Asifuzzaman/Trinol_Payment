from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, JsonValue
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from payflux.auth import DB, Actor
from payflux.consumption import PaymentOutput
from payflux.models import LedgerEntry, Payment, PaymentMatch
from payflux.permissions import require_capability
from payflux.tenancy import application, membership

router = APIRouter(
    prefix="/api/v1/organizations/{organization_id}/applications/{application_id}/payments",
    tags=["Payments"],
)


class LedgerOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    entry_type: str
    payload: dict[str, JsonValue]
    created_at: datetime


class PaymentDetail(PaymentOutput):
    match_method: str
    reason_codes: list[str]
    timeline: list[LedgerOutput]


async def payment_detail(db: AsyncSession, payment: Payment) -> PaymentDetail:
    match = await db.scalar(
        select(PaymentMatch).where(
            PaymentMatch.organization_id == payment.organization_id,
            PaymentMatch.payment_id == payment.id,
        )
    )
    assert match
    linked = or_(
        LedgerEntry.payment_id == payment.id,
        LedgerEntry.transaction_id == payment.transaction_id,
    )
    if payment.order_id:
        linked = or_(linked, LedgerEntry.order_id == payment.order_id)
    entries = list(
        await db.scalars(
            select(LedgerEntry)
            .where(
                LedgerEntry.organization_id == payment.organization_id,
                linked,
            )
            .order_by(LedgerEntry.created_at, LedgerEntry.id)
        )
    )
    return PaymentDetail(
        **PaymentOutput.model_validate(payment).model_dump(),
        match_method=match.method,
        reason_codes=match.reason_codes,
        timeline=[LedgerOutput.model_validate(entry) for entry in entries],
    )


@router.get("", response_model=list[PaymentOutput])
async def list_payments(
    organization_id: UUID,
    application_id: UUID,
    user: Actor,
    db: DB,
    status: Literal["CONFIRMED", "REVERSED"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[Payment]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "payments.read")
    await application(db, member, application_id)
    query = select(Payment).where(
        Payment.organization_id == organization_id,
        Payment.application_id == application_id,
    )
    if status:
        query = query.where(Payment.status == status)
    return list(
        await db.scalars(
            query.order_by(Payment.confirmed_at.desc(), Payment.id).limit(limit).offset(offset)
        )
    )


@router.get("/{payment_id}", response_model=PaymentDetail)
async def get_payment(
    organization_id: UUID,
    application_id: UUID,
    payment_id: UUID,
    user: Actor,
    db: DB,
) -> PaymentDetail:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "payments.read")
    await application(db, member, application_id)
    payment = await db.scalar(
        select(Payment).where(
            Payment.id == payment_id,
            Payment.organization_id == organization_id,
            Payment.application_id == application_id,
        )
    )
    if payment is None:
        raise HTTPException(404, "PAYMENT_NOT_FOUND")
    return await payment_detail(db, payment)
