"""A Hue Bridge without hardware. The real hueify client talks to it."""

import asyncio
import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx2
from hueify import Hue, ReconnectPolicy

from circadia.adapters.hue import HueLights
from circadia.application import Clock
from circadia.config import Config
from circadia.domain import LightAvailabilityEvent, ManualLightChangeEvent

type Respond = Callable[[httpx2.Request], Awaitable[httpx2.Response]]
type Report = Callable[[str, ManualLightChangeEvent | LightAvailabilityEvent], None]

_RESOURCES = "/clip/v2/resource/"
_SETTLED_MARKER_ID = "00000000-0000-4000-8000-0000000000ff"
_END_OF_STREAM = b""


class FakeBridge(httpx2.AsyncBaseTransport):
    def __init__(self, respond_to_other_requests: Respond | None = None) -> None:
        self.inventory: dict[str, list[dict[str, object]]] = {
            "light": [],
            "room": [],
            "scene": [],
            "zigbee_connectivity": [],
        }
        self.inventory_ready = asyncio.Event()
        self.inventory_ready.set()
        self.writes: list[tuple[str, dict[str, object]]] = []
        self.rejections = 0
        self.hue = Hue(
            bridge_ip="127.0.0.1",
            app_key="test-application-key-for-fixture",
            reconnect=ReconnectPolicy(initial_backoff=0.01),
            transport=self,
        )
        self._respond = respond_to_other_requests or self._accept_write
        self._chunks: asyncio.Queue[bytes] = asyncio.Queue()

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/eventstream/clip/v2":
            if self.rejections:
                self.rejections -= 1
                return httpx2.Response(403)
            headers = {"Content-Type": "text/event-stream"}
            return httpx2.Response(200, headers=headers, content=self._events())
        resource = request.url.path.removeprefix(_RESOURCES)
        if request.method == "GET" and resource in self.inventory:
            await self.inventory_ready.wait()
            return httpx2.Response(
                200, json={"data": self.inventory[resource], "errors": []}
            )
        return await self._respond(request)

    @asynccontextmanager
    async def follow(
        self, config: Config, clock: Clock, report: Report
    ) -> AsyncGenerator[HueLights]:
        async with self.hue, asyncio.TaskGroup() as tasks:
            lights = HueLights(self.hue, config, clock)
            following = tasks.create_task(lights.follow(report))
            await self.settle()
            yield lights
            following.cancel()

    def report(self, kind: str, resource: str, **changes: object) -> None:
        message = [
            {"type": "update", "data": [{"id": resource, "type": kind, **changes}]}
        ]
        self._chunks.put_nowait(f"data: {json.dumps(message)}\n\n".encode())

    def disconnect(self) -> None:
        self._chunks.put_nowait(_END_OF_STREAM)

    async def settle(self) -> None:
        self.report("bridge_home", _SETTLED_MARKER_ID)
        await asyncio.wait_for(self._chunks.join(), 5)
        await until(lambda: not self.hue.events.pending_events)

    async def _accept_write(self, request: httpx2.Request) -> httpx2.Response:
        assert request.method == "PUT"
        kind, resource = request.url.path.removeprefix(_RESOURCES).split("/")
        self.writes.append((resource, json.loads(request.content)))
        return httpx2.Response(200, json={"data": [{"rid": resource, "rtype": kind}]})

    async def _events(self) -> AsyncGenerator[bytes]:
        while chunk := await self._chunks.get():
            yield chunk
            self._chunks.task_done()
        self._chunks.task_done()


async def until(done: Callable[[], bool]) -> None:
    async with asyncio.timeout(5):
        while not done():  # noqa: ASYNC110 -- hueify offers no event for these conditions.
            await asyncio.sleep(0)
