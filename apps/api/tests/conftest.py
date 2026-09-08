import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    url = os.environ.get("PAYFLUX_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set PAYFLUX_TEST_DATABASE_URL to a migrated PostgreSQL test database")
    if not (make_url(url).database or "").endswith("_test"):
        raise ValueError("Integration checks require a database name ending in _test")
    engine = create_async_engine(url)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        factory = async_sessionmaker(
            connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        async with factory() as session:
            yield session
        await transaction.rollback()
    await engine.dispose()
