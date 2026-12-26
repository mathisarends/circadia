import asyncio
from collections import deque
from collections.abc import Awaitable
from typing import NamedTuple, Protocol

_MAX_EVENTS = 256


class _Publisher(Protocol):
    def publish(
        self, topic: str, payload: str, /, *, qos: int, retain: bool
    ) -> Awaitable[None]: ...


class _Publication(NamedTuple):
    topic: str
    payload: str


class Feed:
    def __init__(self) -> None:
        self.changed = asyncio.Event()
        self._states: dict[str, str] = {}
        self._pending: dict[str, str] = {}
        self._events: deque[_Publication] = deque(maxlen=_MAX_EVENTS)
        self._connected = False

    def reconcile(self, topic: str) -> None:
        if topic not in self._states:
            self.remove(topic)

    def remove(self, topic: str) -> None:
        self.retain(topic, "")

    def retain(self, topic: str, payload: str) -> None:
        if self._states.get(topic) != payload:
            self._states[topic] = payload
            self._pending[topic] = payload
            self.changed.set()

    def send(self, topic: str, payload: str) -> None:
        if self._connected:
            self._events.append(_Publication(topic, payload))
            self.changed.set()

    async def connect(self, client: _Publisher) -> None:
        self._pending = self._states.copy()
        await self.flush(client)
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False
        self._events.clear()

    async def flush(self, client: _Publisher) -> None:
        self.changed.clear()
        updates, self._pending = self._pending, {}
        for topic, payload in updates.items():
            await client.publish(topic, payload, qos=1, retain=True)
            if not payload and self._states.get(topic) == "":
                del self._states[topic]
        events = tuple(self._events)
        self._events.clear()
        for topic, payload in events:
            await client.publish(topic, payload, qos=1, retain=False)
