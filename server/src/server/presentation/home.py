"""Everything at once, then every change: the live picture that all screens share."""

from collections.abc import AsyncIterator

from fastapi_canon import Inject
from fastapi_canon.integrations.websockets import WebSocketChannel

from server.application.home_view import HomeView
from server.presentation import contracts, mapping

channel = WebSocketChannel(namespace="home")


@channel.method("snapshot", summary="Read the whole home, numbered like the changes.")
async def _snapshot(view: Inject[HomeView]) -> contracts.Snapshot:
    return mapping.snapshot(view.snapshot())


@channel.stream(
    "changed",
    summary="Send every change with the next number. After a gap, read a new snapshot.",
)
async def _changed(view: Inject[HomeView]) -> AsyncIterator[contracts.Change]:
    async for change in view.changes():
        yield mapping.change(change)
