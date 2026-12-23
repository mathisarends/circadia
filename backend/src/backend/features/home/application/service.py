from backend.features.home.domain import Home, HomeNotFoundError, HomeRepository


class HomeService:
    def __init__(self, homes: HomeRepository) -> None:
        self._homes = homes

    async def get(self) -> Home:
        home = await self._homes.get()
        if home is None:
            raise HomeNotFoundError
        return home

    async def save(self, home: Home) -> None:
        await self._homes.save(home)
