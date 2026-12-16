"""Read the changes of a home view the way one connected screen does."""

import asyncio

from server.application.home_view import Change, HomeView


class Screen:
    def __init__(self, view: HomeView) -> None:
        self._feed = view.changes()
        self._pending = asyncio.ensure_future(anext(self._feed))

    async def start(self) -> "Screen":
        # The feed counts the screen from its first read on.
        await asyncio.sleep(0)
        return self

    async def take(self, count: int) -> list[Change]:
        changes: list[Change] = []
        async with asyncio.timeout(5):
            for _ in range(count):
                changes.append(await self._pending)
                self._pending = asyncio.ensure_future(anext(self._feed))
        return changes

    async def nothing_left(self) -> bool:
        await asyncio.sleep(0)
        return not self._pending.done()

    async def close(self) -> None:
        self._pending.cancel()
        await asyncio.gather(self._pending, return_exceptions=True)


async def watch(view: HomeView) -> Screen:
    return await Screen(view).start()
