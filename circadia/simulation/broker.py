import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager

from z2mify.transport import Message, Session, Transport

_EMPTY_REGISTRY = (
    Message("zigbee2mqtt/bridge/devices", b"[]", retain=True),
    Message("zigbee2mqtt/bridge/groups", b"[]", retain=True),
)


class TraceBroker(Transport):
    """A broker in memory that delivers a trace's messages to one z2mify client.

    The client starts with an empty device inventory, so it is ready before the trace
    lists any devices.
    """

    def __init__(self) -> None:
        self._queue: asyncio.Queue[Message] = asyncio.Queue()
        for message in _EMPTY_REGISTRY:
            self._queue.put_nowait(message)

    @asynccontextmanager
    async def connect(self) -> AsyncGenerator[Session]:
        yield _TraceSession(self._queue)

    async def deliver(self, topic: str, payload: bytes, *, retain: bool) -> None:
        """Pass a message to the connected client and wait until it has handled it."""
        self._queue.put_nowait(Message(topic, payload, retain=retain))
        await self._queue.join()


class _TraceSession(Session):
    def __init__(self, queue: asyncio.Queue[Message]) -> None:
        self._queue = queue

    async def subscribe(self, topic_filter: str) -> None:
        """Every message reaches the only client."""

    async def publish(self, topic: str, payload: bytes, *, retain: bool = False) -> None:
        # z2mify waits for its own message to know the retained messages have arrived.
        self._queue.put_nowait(Message(topic, payload, retain=retain))

    async def messages(self) -> AsyncIterator[Message]:
        while True:
            message = await self._queue.get()
            try:
                yield message
            finally:
                # The client asks for the next message only after handling this one.
                self._queue.task_done()
