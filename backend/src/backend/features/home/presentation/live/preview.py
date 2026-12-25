import asyncio
from collections.abc import AsyncIterator

from fastapi_canon import Inject, WebSocketNamespace

from backend.features.home.application import PreviewSession
from backend.features.home.domain import Light
from backend.features.home.presentation.errors import (
    DEVICE_NOT_FOUND_ERROR,
    PREVIEW_NOT_HELD_ERROR,
)
from backend.features.home.presentation.schema import LightSchema, PreviewHeldEvent

namespace = WebSocketNamespace("preview", raises=[DEVICE_NOT_FOUND_ERROR])


@namespace.stream(
    summary="Keep the lamps of a room for this screen until the stream ends."
)
async def hold(
    room_id: str, session: Inject[PreviewSession]
) -> AsyncIterator[PreviewHeldEvent]:
    async with session.hold(room_id):
        yield PreviewHeldEvent(room_id=room_id)
        until_cancelled = asyncio.Event()
        await until_cancelled.wait()


@namespace.method(
    summary="Show light on lamps of a held room.",
    raises=[PREVIEW_NOT_HELD_ERROR],
    idempotent=True,
)
async def show(
    room_id: str, lights: dict[str, LightSchema], session: Inject[PreviewSession]
) -> None:
    lamps = {
        lamp: Light(light.brightness, light.warmth) for lamp, light in lights.items()
    }
    await session.show(room_id, lamps)
