import asyncio
import logging
import time
from collections import deque
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import NotRequired, TypedDict, cast
from zoneinfo import ZoneInfo

from hueify.clip.models import Light, LightEvent
from pydantic import JsonValue

from circadia.adapters.encoding import encode
from circadia.adapters.history_store import Entry, EventStore
from circadia.adapters.room_api import state_payload
from circadia.adapters.status import lamp_report, room_status
from circadia.adapters.zigbee_history import Packet, PacketFields, ZigbeeHistory
from circadia.application import Clock, correlation_id
from circadia.config import Config
from circadia.domain import (
    Event,
    LightAvailabilityEvent,
    ManualLightChangeEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    State,
    zigbee_ready,
)

_LOG = logging.getLogger(__name__)
_BATCH_SECONDS = 3
_MAX_PENDING = 4096


class _Reading(TypedDict):
    sensor: str
    active: bool | None
    lux: float | None
    battery: float | None


class _Manual(TypedDict):
    light: str | None
    on: bool | None
    properties: frozenset[str]


class _LampReading(TypedDict):
    lamp: str
    on: bool | None
    brightness: float | None
    echo: bool
    kelvin: NotRequired[int]
    color: NotRequired[str]
    raw: NotRequired[dict[str, JsonValue]]


class _JournalFields(PacketFields, total=False):
    event: Event | Light | LightEvent
    echo: bool
    state: State
    elapsed: float
    event_type: str
    automatic_off: bool


@dataclass(frozen=True, slots=True)
class _Observation:
    at: datetime
    received_ns: int
    config: Config
    kind: str
    room: str
    fields: _JournalFields
    cause: str | None


class Recorder:
    def __init__(self, config: Config, clock: Clock) -> None:
        self._clock = clock
        self._config = config
        self._pending: deque[_Observation] = deque(maxlen=_MAX_PENDING)
        self._lost = 0

    def rebind(self, config: Config) -> None:
        self._config = config

    def observe(self, room: str, event: Event) -> None:
        match event:
            case SensorReportEvent() | SensorAvailabilityEvent():
                self.record("sensor", room, event=event)
            case ManualLightChangeEvent():
                self.record("manual", room, event=event)
            case LightAvailabilityEvent():
                self.record("connectivity", room, event=event)

    def record(self, kind: str, room: str, **fields: object) -> None:
        if len(self._pending) == _MAX_PENDING:
            self._lost += 1
        self._pending.append(
            _Observation(
                self._clock.local().astimezone(UTC),
                time.time_ns(),
                self._config,
                kind,
                room,
                cast(_JournalFields, fields),
                correlation_id.get(),
            )
        )

    async def run(self, stop: asyncio.Event) -> None:
        settings = self._config.home.history
        if settings is None:
            return
        writer = _Writer(Path(settings.path), timedelta(days=int(settings.keep[:-1])))
        while True:
            stopping = stop.is_set()
            batch, self._pending = self._pending, deque(maxlen=_MAX_PENDING)
            lost, self._lost = self._lost, 0
            now = self._clock.local().astimezone(UTC)
            if batch or lost or writer.due(now):
                await asyncio.to_thread(writer.flush, batch, now, lost)
            if stopping:
                return
            try:
                await asyncio.wait_for(stop.wait(), _BATCH_SECONDS)
            except TimeoutError:
                pass


@asynccontextmanager
async def recording(config: Config, clock: Clock) -> AsyncGenerator[Recorder | None]:
    if config.home.history is None:
        yield None
        return
    recorder = Recorder(config, clock)
    stop = asyncio.Event()
    task = asyncio.create_task(recorder.run(stop))
    try:
        yield recorder
    finally:
        stop.set()
        await task


class _Writer:
    def __init__(self, path: Path, keep: timedelta) -> None:
        self._store = EventStore(path)
        self._keep = keep
        self._purged: date | None = None
        self._zigbee = ZigbeeHistory()
        self._lost = 0

    def flush(self, batch: deque[_Observation], now: datetime, lost: int) -> None:
        if lost:
            _LOG.warning("History queue overflow, dropped %d events", lost)
            self._lost += lost
        entries = []
        for item in batch:
            try:
                entries.extend(self._entries(item))
            except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
                self._lost += 1
                _LOG.warning("Skipped invalid history input of kind %s", item.kind)
        if self._lost:
            entries.append(Entry(now, "", "gap", encode({"dropped": self._lost})))
        try:
            cutoff = now - self._keep if self.due(now) else None
            self._store.append(entries, purge_before=cutoff)
        except (ValueError, OSError, OverflowError) as exc:
            self._lost += len(batch)
            _LOG.warning("Cannot write history, lighting continues (%s)", exc)
        else:
            self._purged = now.date()
            self._lost = 0

    def due(self, now: datetime) -> bool:
        return self._purged != now.date()

    def _entries(self, item: _Observation) -> Iterator[Entry]:
        if item.kind == "packet":
            packet = Packet(item.at, item.received_ns, item.fields["message"], item.cause)
            yield from self._zigbee.receive(item.config, packet)
            return
        payload = _encode_observation(item)
        yield Entry(item.at, item.room, item.kind, payload, item.cause, item.received_ns)


def _encode_observation(item: _Observation) -> str:
    fields = item.fields
    room = item.room
    if item.kind == "state":
        return _encode_room_state(item)
    if item.kind == "sensor":
        event = fields["event"]
        if not isinstance(event, (SensorAvailabilityEvent, SensorReportEvent)):
            raise TypeError("Expected a sensor event")
        sensors = item.config.rooms[room].settings.sensors
        alias = next(
            (name for name, spec in sensors.items() if spec.zigbee == event.sensor), event.sensor
        )
        if isinstance(event, SensorAvailabilityEvent):
            return encode({"sensor": alias, "online": event.online})
        reading = _Reading(sensor=alias, active=event.active, lux=event.lux, battery=event.battery)
        return encode(reading)
    if item.kind in ("manual", "connectivity"):
        event = fields["event"]
        if not isinstance(event, (LightAvailabilityEvent, ManualLightChangeEvent)):
            raise TypeError("Expected a light event")
        lamp = item.config.lamp_names(room).get(event.light) if event.light is not None else None
        if isinstance(event, LightAvailabilityEvent):
            return encode({"light": lamp, "online": event.online})
        manual = _Manual(light=lamp, on=event.on, properties=event.properties)
        return encode(manual)
    if item.kind == "hue":
        event = fields["event"]
        if not isinstance(event, (Light, LightEvent)):
            raise TypeError("Expected a Hue event")
        return encode(_lamp(item, event))
    return encode(fields)


def _encode_room_state(item: _Observation) -> str:
    fields = item.fields
    state = fields["state"]
    spec = item.config.rooms[item.room]
    mqtt_payload = state_payload(
        state,
        policy=spec.policy,
        zigbee_is_ready=zigbee_ready(spec.policy, state),
        observed=item.at,
        elapsed=fields["elapsed"],
    )
    at = item.at.astimezone(ZoneInfo(item.config.timezone))
    status = room_status(item.config, item.room, mqtt_payload, at)
    return encode(
        {
            **asdict(status),
            "trigger": fields["event_type"],
            "automatic_off": fields["automatic_off"],
        }
    )


def _lamp(item: _Observation, event: Light | LightEvent) -> _LampReading:
    lamp = item.config.lamp_names(item.room)[str(event.id)]
    report = lamp_report(event)
    result: _LampReading = {
        "lamp": lamp,
        "on": report.on,
        "brightness": report.brightness,
        "echo": item.fields.get("echo", False),
    }
    if report.kelvin is not None:
        result["kelvin"] = report.kelvin
    elif report.color is not None:
        result["color"] = report.color
    if isinstance(event, LightEvent):
        result["raw"] = event.model_dump(mode="json", exclude_none=True)
    return result
