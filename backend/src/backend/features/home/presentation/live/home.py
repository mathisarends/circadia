from collections.abc import AsyncIterator

from fastapi_canon import Inject, WebSocketNamespace

from backend.features.home.application import LiveHome
from backend.features.home.presentation.errors import HOME_REJECTED_ERROR
from backend.features.home.presentation.mapper import (
    to_event_schema,
    to_home_change,
    to_home_schema,
)
from backend.features.home.presentation.schema import (
    HomeChangeSchema,
    HomeEventSchema,
    HomeSchema,
)

namespace = WebSocketNamespace("home")


@namespace.stream(summary="Send the whole home first, then every change.")
async def watch(live: Inject[LiveHome]) -> AsyncIterator[HomeEventSchema]:
    async for event in live.watch():
        yield to_event_schema(event)


@namespace.method(
    summary="Save the changed parts and return the home as it is now.",
    raises=[HOME_REJECTED_ERROR],
)
async def change(params: HomeChangeSchema, live: Inject[LiveHome]) -> HomeSchema:
    await live.change(to_home_change(params))
    return to_home_schema(live.home)
