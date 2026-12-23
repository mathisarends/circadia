from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from backend.features.health.domain import ServiceNotReadyError
from backend.features.health.infrastructure.readiness import DatabaseReadinessCheck


async def test_reports_an_unreachable_database(tmp_path: Path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'missing' / 'ready.db'}")
    async with AsyncSession(engine) as session:
        with pytest.raises(ServiceNotReadyError):
            await DatabaseReadinessCheck(session).check()
