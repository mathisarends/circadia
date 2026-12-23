import asyncio
from collections.abc import AsyncIterator

from fastapi_canon import Inject, WebSocket, WebSocketNamespace, gate
from starlette.requests import HTTPConnection

from backend.env import EnvSettings
from backend.features.home.application import LiveHome, PreviewSession
from backend.features.home.domain import Light

from .errors import (
    DEVICE_NOT_FOUND_ERROR,
    FORBIDDEN_ORIGIN_ERROR,
    HOME_REJECTED_ERROR,
    PREVIEW_NOT_HELD_ERROR,
)
from .mapper import to_event_schema, to_home_change, to_home_schema
from .schema import HomeChangeSchema, HomeEventSchema, HomeSchema, LightSchema, PreviewHeldEvent

_home = WebSocketNamespace("home")
_preview = WebSocketNamespace("preview", raises=[DEVICE_NOT_FOUND_ERROR])


@_home.stream(summary="Send the whole home first, then every change.")
async def watch(live: Inject[LiveHome]) -> AsyncIterator[HomeEventSchema]:
    async for event in live.watch():
        yield to_event_schema(event)


@_home.method(
    summary="Save the changed parts and return the home as it is now.", raises=[HOME_REJECTED_ERROR]
)
async def change(params: HomeChangeSchema, live: Inject[LiveHome]) -> HomeSchema:
    await live.change(to_home_change(params))
    return to_home_schema(live.home)


@_preview.stream(summary="Keep the lamps of a room for this screen until the stream ends.")
async def hold(room_id: str, session: Inject[PreviewSession]) -> AsyncIterator[PreviewHeldEvent]:
    async with session.hold(room_id):
        yield PreviewHeldEvent(room_id=room_id)
        until_cancelled = asyncio.Event()
        await until_cancelled.wait()


@_preview.method(
    summary="Show light on lamps of a held room.",
    raises=[PREVIEW_NOT_HELD_ERROR],
    idempotent=True,
)
async def show(
    room_id: str, lights: dict[str, LightSchema], session: Inject[PreviewSession]
) -> None:
    lamps = {lamp: Light(light.brightness, light.warmth) for lamp, light in lights.items()}
    await session.show(room_id, lamps)


@gate(denied=FORBIDDEN_ORIGIN_ERROR)
async def _trusted_origin(connection: HTTPConnection, settings: Inject[EnvSettings]) -> bool:
    is_browser = "origin" in connection.headers
    return not is_browser or connection.headers["origin"] == settings.frontend_base_url


live_socket = WebSocket("/live", namespaces=[_home, _preview], requires=_trusted_origin)
