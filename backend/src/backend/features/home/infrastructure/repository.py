from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession

from backend.features.home.domain import Home, HomeRepository
from backend.features.home.infrastructure.orm import HomeRow

_ONLY_HOME_ID = 1
_HOME_ADAPTER = TypeAdapter(Home)


class SqlHomeRepository(HomeRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self) -> Home | None:
        row = await self._session.get(HomeRow, _ONLY_HOME_ID)
        return _HOME_ADAPTER.validate_python(row.layout) if row is not None else None

    async def save(self, home: Home) -> None:
        layout = _HOME_ADAPTER.dump_python(home, mode="json")
        await self._session.merge(HomeRow(id=_ONLY_HOME_ID, layout=layout))
        await self._session.flush()
