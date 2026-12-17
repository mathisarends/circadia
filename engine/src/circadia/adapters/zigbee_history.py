"""Observe the engine's own MQTT session, including retained and repeated reports."""

import json
from collections import deque
from collections.abc import AsyncGenerator, AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from z2mify.transport import Message, Session, Transport

from circadia.adapters.encoding import encode
from circadia.adapters.history_store import Entry
from circadia.application import Journal, correlated
from circadia.config import Config

_PREFIX = "zigbee2mqtt/"
_DEVICES = _PREFIX + "bridge/devices"
_STATE = _PREFIX + "bridge/state"
_AVAILABILITY = "/availability"


class RecordingTransport(Transport):
    def __init__(self, source: Transport, history: Journal) -> None:
        self._source = source
        self._history = history

    def connect(self) -> AbstractAsyncContextManager[Session]:
        return self._connect()

    @asynccontextmanager
    async def _connect(self) -> AsyncGenerator[Session]:
        async with self._source.connect() as session:
            yield _Session(session, self._history)


@dataclass(frozen=True, slots=True)
class Packet:
    at: datetime
    received_ns: int
    message: Message
    cause: str | None

    def entry(self, kind: str, room: str, payload: object, sensor: str | None = None) -> Entry:
        fields = {"topic": self.message.topic, "retained": self.message.retain, "payload": payload}
        if sensor is not None:
            fields["sensor"] = sensor
        return Entry(self.at, room, kind, encode(fields), self.cause, self.received_ns)


class ZigbeeHistory:
    """Resolve topics on the writer thread. Never save a whole home's device inventory."""

    def __init__(self) -> None:
        self._addresses: dict[str, str] = {}
        # The broker can deliver availability before the first list of devices.
        self._pending: deque[Packet] = deque(maxlen=256)
        self._loaded = False

    def receive(self, config: Config, packet: Packet) -> Iterator[Entry]:
        topic = packet.message.topic
        if topic == _DEVICES:
            yield from self._devices(config, packet)
        elif topic == _STATE:
            yield packet.entry("bridge", "", _payload(packet.message))
        elif not topic.startswith(_PREFIX + "bridge/"):
            if self._loaded:
                yield from self._reading(config, packet)
            else:
                self._pending.append(packet)

    def _devices(self, config: Config, packet: Packet) -> Iterator[Entry]:
        devices = json.loads(packet.message.payload)
        if not isinstance(devices, list):
            return
        known = {}
        for device in devices:
            if not isinstance(device, dict):
                continue
            address, name = device.get("ieee_address"), device.get("friendly_name")
            if isinstance(address, str) and isinstance(name, str):
                known[address.lower()] = device
        if devices and not known:
            return
        self._addresses = {device["friendly_name"]: key for key, device in known.items()}
        self._loaded = True
        for room in config.rooms:
            sensors = config.sensors_for(room)
            if sensors:
                devices = [known[key] for key in sensors if key in known]
                yield packet.entry("devices", room, devices)
        while self._pending:
            yield from self._reading(config, self._pending.popleft())

    def _reading(self, config: Config, packet: Packet) -> Iterator[Entry]:
        name = packet.message.topic.removeprefix(_PREFIX)
        availability = name not in self._addresses and name.endswith(_AVAILABILITY)
        if availability:
            name = name.removesuffix(_AVAILABILITY)
        address = self._addresses.get(name)
        if address is None:
            return
        for room, spec in config.rooms.items():
            for alias, sensor in spec.settings.sensors.items():
                if sensor.zigbee == address:
                    kind = "availability" if availability else "zigbee"
                    yield packet.entry(kind, room, _payload(packet.message), alias)
                    return


class _Session(Session):
    def __init__(self, source: Session, history: Journal) -> None:
        self._source = source
        self._history = history

    async def subscribe(self, topic_filter: str) -> None:
        await self._source.subscribe(topic_filter)

    async def publish(self, topic: str, payload: bytes, *, retain: bool = False) -> None:
        await self._source.publish(topic, payload, retain=retain)

    def messages(self) -> AsyncIterator[Message]:
        return self._messages()

    async def _messages(self) -> AsyncIterator[Message]:
        async for message in self._source.messages():
            if not message.topic.startswith(_PREFIX):
                yield message
                continue
            # z2mify handles a message synchronously before requesting the next one.
            with correlated(uuid4().hex):
                self._history.record("packet", "", message=message)
                yield message


def _payload(message: Message) -> object:
    if message.payload in (b"online", b"offline"):
        return message.payload.decode()
    return json.loads(message.payload)
