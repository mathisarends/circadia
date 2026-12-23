import asyncio
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager

from backend.features.home.domain import LampId, Light, PreviewNotHeldError, RoomId

from .ports import RoomPreview


class PreviewSession:
    def __init__(self, preview: RoomPreview) -> None:
        self._preview = preview
        self._held: set[RoomId] = set()

    @asynccontextmanager
    async def hold(self, room_id: RoomId) -> AsyncGenerator[None]:
        await self._preview.hold(room_id)
        self._held.add(room_id)
        try:
            yield
        finally:
            self._held.discard(room_id)
            await asyncio.shield(self._preview.release(room_id))

    async def show(self, room_id: RoomId, lights: Mapping[LampId, Light]) -> None:
        if room_id not in self._held:
            raise PreviewNotHeldError
        await self._preview.show(room_id, lights)
