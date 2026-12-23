from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path

import pytest
from doubles.homes import SAMPLE_HOME
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from backend.features.home.infrastructure.orm import HomeRow
from backend.features.home.infrastructure.repository import SqlHomeRepository


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'home.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(HomeRow.metadata.create_all)
    yield engine
    await engine.dispose()


async def test_has_no_home_before_the_first_save(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session:
        assert await SqlHomeRepository(session).get() is None


async def test_a_later_transaction_reads_the_latest_home(engine: AsyncEngine) -> None:
    without_doors = replace(SAMPLE_HOME, doors=())

    async with AsyncSession(engine) as session, session.begin():
        await SqlHomeRepository(session).save(SAMPLE_HOME)
    async with AsyncSession(engine) as session, session.begin():
        await SqlHomeRepository(session).save(without_doors)

    async with AsyncSession(engine) as session:
        assert await SqlHomeRepository(session).get() == without_doors
