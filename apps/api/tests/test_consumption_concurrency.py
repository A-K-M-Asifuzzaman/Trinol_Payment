import asyncio
import os
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
from payflux.auth import digest
from payflux.consumption import ConfirmInput, consume_transaction, verify_transaction
from payflux.models import (
    ApiKey,
    Application,
    AuditLog,
    IncomingTransaction,
    LedgerEntry,
    Organization,
    OutboxEvent,
    Payment,
    PaymentMatch,
    ReceiverAccount,
    TransactionReservation,
    UsageEvent,
    User,
    now,
)
from payflux.transactions import TransactionLookup
from sqlalchemy import delete, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


async def test_parallel_reserve_and_confirm_have_one_winner() -> None:
    url = os.environ["PAYFLUX_TEST_DATABASE_URL"]
    assert (make_url(url).database or "").endswith("_test")
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    user_id, org_id, app_id, receiver_id, transaction_id, key_id = [uuid4() for _ in range(6)]
    try:
        async with factory() as db:
            db.add_all(
                [
                    User(
                        id=user_id,
                        email=f"race-{user_id}@example.com",
                        password_hash="test",
                        email_verified_at=now(),
                    ),
                    Organization(id=org_id, name="Consumption race"),
                ]
            )
            await db.flush()
            db.add_all(
                [
                    Application(id=app_id, organization_id=org_id, name="Race", environment="test"),
                    ReceiverAccount(
                        id=receiver_id,
                        organization_id=org_id,
                        provider="BKASH",
                        environment="test",
                        label="Race",
                        phone_encrypted="test",
                        phone_hash=digest("receiver"),
                        last4="5678",
                        status="ACTIVE",
                    ),
                ]
            )
            await db.flush()
            db.add_all(
                [
                    ApiKey(
                        id=key_id,
                        organization_id=org_id,
                        application_id=app_id,
                        created_by=user_id,
                        name="Race",
                        prefix="pf_test_race0000",
                        key_hash=digest(str(key_id)),
                        scopes=["transactions.read", "orders.write"],
                    ),
                    IncomingTransaction(
                        id=transaction_id,
                        organization_id=org_id,
                        receiver_id=receiver_id,
                        environment="test",
                        provider="BKASH",
                        sender_encrypted="test",
                        sender_hash=digest("sender"),
                        sender_last4="5678",
                        amount_minor=50000,
                        provider_transaction_id=f"RACE-{transaction_id}",
                        payment_reference="RACE-1",
                        occurred_at=now(),
                        source="SIMULATOR",
                        source_hash=digest(str(transaction_id)),
                        parser_version="fixture-1",
                        confidence=100,
                    ),
                ]
            )
            await db.commit()

        async def reserve() -> object:
            async with factory() as db:
                key = await db.get(ApiKey, key_id)
                assert key
                try:
                    return await verify_transaction(
                        TransactionLookup(
                            transaction_id=transaction_id,
                            expected_amount_minor=50000,
                        ),
                        SimpleNamespace(state=SimpleNamespace(request_id=str(uuid4()))),
                        key,
                        db,
                    )
                except HTTPException as error:
                    await db.rollback()
                    return error.detail

        reservations = await asyncio.gather(reserve(), reserve())
        winner = next(result for result in reservations if not isinstance(result, str))
        assert reservations.count("TRANSACTION_RESERVED") == 1

        async def confirm() -> object:
            async with factory() as db:
                key = await db.get(ApiKey, key_id)
                assert key
                try:
                    payment = await consume_transaction(
                        db,
                        key,
                        ConfirmInput(
                            transaction_id=transaction_id,
                            expected_amount_minor=50000,
                            reservation_id=winner.reservation_id,
                            reservation_token=winner.reservation_token,
                        ),
                    )
                    await db.commit()
                    return payment.id
                except HTTPException as error:
                    await db.rollback()
                    return error.detail

        confirmations = await asyncio.gather(confirm(), confirm())
        assert confirmations.count("TRANSACTION_ALREADY_CONSUMED") == 1
        async with factory() as db:
            for model in [Payment, PaymentMatch, OutboxEvent]:
                assert (
                    await db.scalar(
                        select(func.count())
                        .select_from(model)
                        .where(model.organization_id == org_id)
                    )
                    == 1
                )
            transaction = await db.get(IncomingTransaction, transaction_id)
            assert transaction and transaction.status == "CONSUMED"
    finally:
        async with factory() as db:
            for model in [
                PaymentMatch,
                LedgerEntry,
                OutboxEvent,
                UsageEvent,
                Payment,
                TransactionReservation,
                AuditLog,
                IncomingTransaction,
                ApiKey,
                ReceiverAccount,
                Application,
            ]:
                await db.execute(delete(model).where(model.organization_id == org_id))
            await db.execute(delete(Organization).where(Organization.id == org_id))
            await db.execute(delete(User).where(User.id == user_id))
            await db.commit()
        await engine.dispose()
