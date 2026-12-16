"""Everything at once, then every change: the live picture that all screens share."""

from collections.abc import AsyncIterator

from fastapi_canon import Inject
from fastapi_canon.integrations.websockets import RpcChannel

from circadia_server.api import contracts, mapping
from circadia_server.home_view import HomeView

channel = RpcChannel(namespace="home")


@channel.method("snapshot", summary="Read the whole home, numbered like the changes.")
async def _snapshot(view: Inject[HomeView]) -> contracts.Snapshot:
    return mapping.snapshot(view.snapshot())


@channel.event(
    "changed",
    summary="Send every change with the next number. After a gap, read a new snapshot.",
)
async def _changed(view: Inject[HomeView]) -> AsyncIterator[contracts.Change]:
    async for change in view.changes():
        yield mapping.change(change)
