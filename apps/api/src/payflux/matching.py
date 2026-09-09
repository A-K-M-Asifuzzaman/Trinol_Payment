from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from payflux.auth import DB, Actor, limit_requests
from payflux.config import settings
from payflux.consumption import ConfirmInput, consume_transaction, reserve_transaction
from payflux.models import (
    Application,
    AuditLog,
    IncomingTransaction,
    LedgerEntry,
    Order,
    OutboxEvent,
    Payment,
    PaymentMatch,
    ReconciliationCase,
    now,
)
from payflux.permissions import require_capability
from payflux.schemas import Input
from payflux.tenancy import membership


async def operator_limit(request: Request, db: DB) -> None:
    await limit_requests(request, db, "operator", settings.operator_attempts_per_minute)


router = APIRouter(
    prefix="/api/v1/organizations/{organization_id}",
    tags=["Reconciliation"],
    dependencies=[Depends(operator_limit)],
)


class CaseOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    application_id: UUID | None
    transaction_id: UUID
    order_id: UUID | None
    payment_id: UUID | None
    decision: str
    status: str
    score: int
    reason_codes: list[str]
    conflicts: list[str]
    candidate_order_ids: list[str]
    resolution_note: str | None


class ManualMatchInput(Input):
    order_id: UUID
    note: str | None = Field(default=None, max_length=500)


class NoteInput(Input):
    note: str = Field(min_length=1, max_length=500)


def exact_order(order: Order, transaction: IncomingTransaction) -> bool:
    return bool(
        order.amount_minor == transaction.amount_minor
        and order.sender_hash == transaction.sender_hash
        and (order.preferred_provider is None or order.preferred_provider == transaction.provider)
        and (
            order.payment_reference is None
            or order.payment_reference == transaction.payment_reference
        )
    )


def related_order(order: Order, transaction: IncomingTransaction) -> bool:
    return bool(
        (transaction.payment_reference and order.payment_reference == transaction.payment_reference)
        or order.amount_minor == transaction.amount_minor
        or order.sender_hash == transaction.sender_hash
    )


async def reconcile_transaction(
    db: AsyncSession, transaction: IncomingTransaction
) -> ReconciliationCase:
    locked = await db.scalar(
        select(IncomingTransaction)
        .where(IncomingTransaction.id == transaction.id)
        .with_for_update()
    )
    assert locked
    transaction = locked
    existing = await db.scalar(
        select(ReconciliationCase).where(ReconciliationCase.transaction_id == transaction.id)
    )
    if existing:
        return existing
    if transaction.status in {"RESERVED", "CONSUMED"}:
        case = ReconciliationCase(
            organization_id=transaction.organization_id,
            transaction_id=transaction.id,
            decision="NO_MATCH",
            status="RESOLVED" if transaction.status == "CONSUMED" else "OPEN",
            score=0,
            reason_codes=[f"TRANSACTION_{transaction.status}"],
            conflicts=[],
            candidate_order_ids=[],
            resolved_at=now() if transaction.status == "CONSUMED" else None,
        )
        db.add(case)
        return case
    candidates = list(
        await db.scalars(
            select(Order)
            .join(
                Application,
                (Application.id == Order.application_id)
                & (Application.organization_id == Order.organization_id),
            )
            .where(
                Order.organization_id == transaction.organization_id,
                Application.environment == transaction.environment,
                Order.receiver_id == transaction.receiver_id,
                Order.status == "AWAITING_PAYMENT",
                Order.created_at <= transaction.occurred_at + timedelta(minutes=2),
                Order.expires_at >= transaction.occurred_at,
            )
            .order_by(Order.created_at, Order.id)
            .with_for_update()
        )
    )
    exact = [order for order in candidates if exact_order(order, transaction)]
    related = [order for order in candidates if related_order(order, transaction)]
    if transaction.status == "AVAILABLE" and len(exact) == 1:
        order = exact[0]
        order.status = "VERIFYING"
        db.add(
            LedgerEntry(
                organization_id=transaction.organization_id,
                order_id=order.id,
                transaction_id=transaction.id,
                entry_type="MATCH_CANDIDATE_FOUND",
                payload={"score": 100},
            )
        )
        reservation, token, _ = await reserve_transaction(
            db,
            transaction.organization_id,
            order.application_id,
            transaction.id,
            f"auto:{transaction.id}",
        )
        payment = await consume_transaction(
            db,
            transaction.organization_id,
            order.application_id,
            ConfirmInput(
                transaction_id=transaction.id,
                expected_amount_minor=transaction.amount_minor,
                reservation_id=reservation.id,
                reservation_token=token,
                order_id=order.id,
            ),
            method="AUTO_MATCH",
        )
        case = ReconciliationCase(
            organization_id=transaction.organization_id,
            application_id=order.application_id,
            transaction_id=transaction.id,
            order_id=order.id,
            payment_id=payment.id,
            decision="AUTO_MATCH",
            status="RESOLVED",
            score=100,
            reason_codes=["EXACT_RECEIVER", "EXACT_AMOUNT", "EXACT_SENDER", "ELIGIBLE_ORDER"],
            conflicts=[],
            candidate_order_ids=[str(order.id)],
            resolved_at=now(),
        )
        db.add(case)
        return case
    review = len(exact) > 1 or bool(related) or transaction.status == "REVIEW"
    review_orders = exact if len(exact) > 1 else related
    if review:
        transaction.status = "REVIEW"
        for order in review_orders:
            order.status = "MANUAL_REVIEW"
        reasons = ["MULTIPLE_CANDIDATES"] if len(exact) > 1 else list(transaction.reason_codes)
        if related and not reasons:
            reasons = ["CONTRADICTORY_EVIDENCE"]
        case = ReconciliationCase(
            organization_id=transaction.organization_id,
            application_id=(
                review_orders[0].application_id
                if review_orders and len({order.application_id for order in review_orders}) == 1
                else None
            ),
            transaction_id=transaction.id,
            order_id=review_orders[0].id if len(review_orders) == 1 else None,
            decision="MANUAL_REVIEW",
            status="OPEN",
            score=50,
            reason_codes=reasons,
            conflicts=["AMBIGUOUS_ORDER"] if len(review_orders) > 1 else [],
            candidate_order_ids=[str(order.id) for order in review_orders],
        )
    else:
        case = ReconciliationCase(
            organization_id=transaction.organization_id,
            transaction_id=transaction.id,
            decision="NO_MATCH",
            status="OPEN",
            score=0,
            reason_codes=["NO_ELIGIBLE_ORDER"],
            conflicts=[],
            candidate_order_ids=[],
        )
        db.add(
            LedgerEntry(
                organization_id=transaction.organization_id,
                transaction_id=transaction.id,
                entry_type="TRANSACTION_UNMATCHED",
                payload={},
            )
        )
    db.add(case)
    if case.application_id:
        event_id = uuid4()
        db.add(
            OutboxEvent(
                id=event_id,
                organization_id=transaction.organization_id,
                application_id=case.application_id,
                event_type="payment.manual_review",
                aggregate_type="transaction",
                aggregate_id=transaction.id,
                payload={
                    "event_id": str(event_id),
                    "event_type": "payment.manual_review",
                    "transaction_id": str(transaction.id),
                    "reason_codes": case.reason_codes,
                },
            )
        )
    return case


@router.get("/reconciliation", response_model=list[CaseOutput])
async def list_cases(
    organization_id: UUID,
    user: Actor,
    db: DB,
    status: Annotated[Literal["OPEN", "RESOLVED"] | None, Query()] = None,
) -> list[ReconciliationCase]:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "payments.read")
    query = select(ReconciliationCase).where(ReconciliationCase.organization_id == organization_id)
    if status:
        query = query.where(ReconciliationCase.status == status)
    return list(await db.scalars(query.order_by(ReconciliationCase.created_at.desc())))


async def locked_case(db: AsyncSession, organization_id: UUID, case_id: UUID) -> ReconciliationCase:
    case = await db.scalar(
        select(ReconciliationCase)
        .where(
            ReconciliationCase.id == case_id,
            ReconciliationCase.organization_id == organization_id,
        )
        .with_for_update()
    )
    if case is None:
        raise HTTPException(404, "RECONCILIATION_CASE_NOT_FOUND")
    return case


@router.post("/reconciliation/{case_id}/match", response_model=CaseOutput)
async def manual_match(
    organization_id: UUID,
    case_id: UUID,
    data: ManualMatchInput,
    user: Actor,
    db: DB,
) -> ReconciliationCase:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "transactions.review")
    case = await locked_case(db, organization_id, case_id)
    if case.status != "OPEN":
        raise HTTPException(409, "RECONCILIATION_ALREADY_RESOLVED")
    transaction = await db.get(IncomingTransaction, case.transaction_id)
    if transaction is None:
        raise HTTPException(409, "RECONCILIATION_STATE_CONFLICT")
    order = await db.scalar(
        select(Order)
        .join(
            Application,
            (Application.id == Order.application_id)
            & (Application.organization_id == Order.organization_id),
        )
        .where(
            Order.id == data.order_id,
            Order.organization_id == organization_id,
            Order.receiver_id == transaction.receiver_id,
            Application.environment == transaction.environment,
        )
    )
    if order is None:
        raise HTTPException(404, "ORDER_NOT_FOUND")
    reservation, token, _ = await reserve_transaction(
        db,
        organization_id,
        order.application_id,
        transaction.id,
        f"manual:{case.id}",
        allow_review=True,
    )
    payment = await consume_transaction(
        db,
        organization_id,
        order.application_id,
        ConfirmInput(
            transaction_id=transaction.id,
            expected_amount_minor=transaction.amount_minor,
            reservation_id=reservation.id,
            reservation_token=token,
            order_id=order.id,
        ),
        method="MANUAL_MATCH",
        allow_order_mismatch=True,
    )
    case.application_id = order.application_id
    case.order_id = order.id
    case.payment_id = payment.id
    case.status = "RESOLVED"
    case.score = 100
    case.reason_codes = case.reason_codes + ["MANUAL_REVIEW_APPROVED"]
    case.resolved_by = user.id
    case.resolution_note = data.note
    case.resolved_at = now()
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action="reconciliation.manual_match",
            resource_id=payment.id,
        )
    )
    await db.commit()
    return case


@router.post("/reconciliation/{case_id}/unrelated", response_model=CaseOutput)
async def mark_unrelated(
    organization_id: UUID,
    case_id: UUID,
    data: NoteInput,
    user: Actor,
    db: DB,
) -> ReconciliationCase:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "transactions.review")
    case = await locked_case(db, organization_id, case_id)
    transaction = await db.scalar(
        select(IncomingTransaction)
        .where(IncomingTransaction.id == case.transaction_id)
        .with_for_update()
    )
    if case.status != "OPEN" or transaction is None or transaction.status == "CONSUMED":
        raise HTTPException(409, "RECONCILIATION_STATE_CONFLICT")
    transaction.status = "REJECTED"
    case.decision = "REJECTED"
    case.status = "RESOLVED"
    case.resolved_by = user.id
    case.resolution_note = data.note
    case.resolved_at = now()
    db.add_all(
        [
            LedgerEntry(
                organization_id=organization_id,
                transaction_id=transaction.id,
                entry_type="TRANSACTION_UNMATCHED",
                payload={"resolution": "UNRELATED"},
            ),
            AuditLog(
                organization_id=organization_id,
                actor_id=user.id,
                action="reconciliation.unrelated",
                resource_id=case.id,
            ),
        ]
    )
    await db.commit()
    return case


@router.post("/reconciliation/{case_id}/note", response_model=CaseOutput)
async def annotate_case(
    organization_id: UUID,
    case_id: UUID,
    data: NoteInput,
    user: Actor,
    db: DB,
) -> ReconciliationCase:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "transactions.review")
    case = await locked_case(db, organization_id, case_id)
    case.resolution_note = data.note
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=user.id,
            action="reconciliation.annotated",
            resource_id=case.id,
        )
    )
    await db.commit()
    return case


@router.post("/payments/{payment_id}/reverse", response_model=CaseOutput)
async def reverse_manual_match(
    organization_id: UUID,
    payment_id: UUID,
    data: NoteInput,
    user: Actor,
    db: DB,
) -> ReconciliationCase:
    member = await membership(db, user.id, organization_id)
    require_capability(member.role, "transactions.review")
    payment = await db.scalar(
        select(Payment)
        .where(Payment.id == payment_id, Payment.organization_id == organization_id)
        .with_for_update()
    )
    match = await db.scalar(
        select(PaymentMatch).where(
            PaymentMatch.payment_id == payment_id,
            PaymentMatch.organization_id == organization_id,
        )
    )
    if payment is None or match is None:
        raise HTTPException(404, "PAYMENT_NOT_FOUND")
    if match.method != "MANUAL_MATCH":
        raise HTTPException(409, "ONLY_MANUAL_MATCH_REVERSIBLE")
    if payment.status != "CONFIRMED":
        raise HTTPException(409, "PAYMENT_ALREADY_REVERSED")
    transaction = await db.scalar(
        select(IncomingTransaction)
        .where(IncomingTransaction.id == payment.transaction_id)
        .with_for_update()
    )
    order = await db.scalar(select(Order).where(Order.id == payment.order_id).with_for_update())
    case = await db.scalar(
        select(ReconciliationCase).where(
            ReconciliationCase.transaction_id == payment.transaction_id
        )
    )
    assert transaction and order and case
    payment.status = "REVERSED"
    transaction.status = "REJECTED"
    order.status = "EXPIRED" if order.expires_at <= now() else "AWAITING_PAYMENT"
    case.decision = "REJECTED"
    case.reason_codes = case.reason_codes + ["MANUAL_MATCH_REVERSED"]
    case.resolution_note = data.note
    event_id = uuid4()
    db.add_all(
        [
            LedgerEntry(
                organization_id=organization_id,
                payment_id=payment.id,
                order_id=order.id,
                transaction_id=transaction.id,
                entry_type="MATCH_REVERSED",
                payload={"reason": data.note},
            ),
            OutboxEvent(
                id=event_id,
                organization_id=organization_id,
                application_id=payment.application_id,
                event_type="payment.reversed",
                aggregate_type="payment",
                aggregate_id=payment.id,
                payload={
                    "event_id": str(event_id),
                    "event_type": "payment.reversed",
                    "payment_id": str(payment.id),
                    "order_id": str(order.id),
                },
            ),
            AuditLog(
                organization_id=organization_id,
                actor_id=user.id,
                action="payment.manual_match_reversed",
                resource_id=payment.id,
            ),
        ]
    )
    await db.commit()
    return case
