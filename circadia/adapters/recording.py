"""Queue observations without waiting for storage. Only the writer touches SQLite."""

import asyncio
import logging
import time
from collections import deque
from collections.abc import AsyncGenerator, Iterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, TypedDict

from hueify import Color
from hueify.clip.models import Light, LightEvent

from circadia.adapters.encoding import encode
from circadia.adapters.history_store import Entry, EventStore
from circadia.adapters.room_api import state_payload
from circadia.adapters.zigbee_history import Packet, ZigbeeHistory
from circadia.application import Clock, correlation_id
from circadia.config import Config
from circadia.domain import (
    Event,
    LightAvailabilityEvent,
    ManualLightChangeEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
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


class _RoomState(TypedDict):
    reason: str
    trigger: str
    automatic_off: bool
    occupied: bool | None
    light_on: bool | None
    scene: str | None
    mode: str | None
    lux: float | None
    manual_override: bool
    off_at: str | None
    automatic_scenes_paused_until: str | None
    active_sensors: list[str]
    unreachable_lamps: list[str]


@dataclass(frozen=True)
class _Observation:
    at: datetime
    received_ns: int
    config: Config
    kind: str
    room: str
    fields: Mapping[str, Any]
    cause: str | None


class Recorder:
    """The loop only appends immutable observations and hands off a batch at a time."""

    def __init__(self, config: Config, clock: Clock) -> None:
        self._clock = clock
        self._config = config
        self._pending: deque[_Observation] = deque(maxlen=_MAX_PENDING)
        self._lost = 0

    def rebind(self, config: Config) -> None:
        self._config = config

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
                fields,
                correlation_id.get(),
            )
        )

    def observe(self, room: str, event: Event) -> None:
        if isinstance(event, SensorReportEvent | SensorAvailabilityEvent):
            self.record("sensor", room, event=event)
        elif isinstance(event, ManualLightChangeEvent):
            self.record("manual", room, event=event)
        elif isinstance(event, LightAvailabilityEvent):
            self.record("connectivity", room, event=event)

    async def run(self, stop: asyncio.Event) -> None:
        settings = self._config.home.history
        if settings is None:
            return
        writer = _Writer(Path(settings.path), timedelta(days=int(settings.keep[:-1])))
        while True:
            stopping = stop.is_set()
            pending, self._pending = self._pending, deque(maxlen=_MAX_PENDING)
            lost, self._lost = self._lost, 0
            now = self._clock.local().astimezone(UTC)
            if pending or lost or writer.due(now):
                await asyncio.to_thread(writer.flush, pending, now, lost)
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

    def due(self, now: datetime) -> bool:
        return self._purged != now.date()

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

    def _entries(self, item: _Observation) -> Iterator[Entry]:
        if item.kind == "packet":
            packet = Packet(item.at, item.received_ns, item.fields["message"], item.cause)
            yield from self._zigbee.receive(item.config, packet)
            return
        fields = _fields(item)
        yield Entry(item.at, item.room, item.kind, encode(fields), item.cause, item.received_ns)


def _fields(item: _Observation) -> Mapping[str, object]:
    fields = item.fields
    room = item.room
    if item.kind == "state":
        return _room_state(item)
    if item.kind == "sensor":
        event = fields["event"]
        sensors = item.config.rooms[room].settings.sensors
        alias = next(
            (name for name, spec in sensors.items() if spec.zigbee == event.sensor), event.sensor
        )
        if isinstance(event, SensorAvailabilityEvent):
            return {"sensor": alias, "online": event.online}
        return _Reading(sensor=alias, active=event.active, lux=event.lux, battery=event.battery)
    if item.kind in ("manual", "connectivity"):
        event = fields["event"]
        lamp = item.config.lamp_names(room).get(event.light)
        if isinstance(event, LightAvailabilityEvent):
            return {"light": lamp, "online": event.online}
        return _Manual(light=lamp, on=event.on, properties=event.properties)
    if item.kind == "hue":
        return _lamp(item, fields["event"])
    return fields


def _room_state(item: _Observation) -> _RoomState:
    """Project the same values the live MQTT client consumes, with room-local names."""
    fields = item.fields
    state = fields["state"]
    spec = item.config.rooms[item.room]
    payload = state_payload(
        state,
        policy=spec.policy,
        zigbee_is_ready=zigbee_ready(spec.policy, state),
        observed=item.at,
        elapsed=fields["elapsed"],
    )
    sensors = {sensor.zigbee: name for name, sensor in spec.settings.sensors.items()}
    lamps = item.config.lamp_names(item.room)
    return {
        "reason": fields["reason"],
        "trigger": fields["event_type"],
        "automatic_off": fields["automatic_off"],
        "occupied": payload["occupied"],
        "light_on": payload["light_on"],
        "scene": payload["scene"],
        "mode": payload["mode"],
        "lux": payload["lux"],
        "manual_override": payload["manual_override"],
        "off_at": payload["off_at"],
        "automatic_scenes_paused_until": payload["automatic_scenes_paused_until"],
        "active_sensors": [sensors.get(key, key) for key in payload["active_sensors"]],
        "unreachable_lamps": [lamps.get(key, key) for key in payload["unreachable_lights"]],
    }


def _lamp(item: _Observation, event: Light | LightEvent) -> Mapping[str, object]:
    lamp = item.config.lamp_names(item.room)[str(event.id)]
    result: dict[str, object] = {
        "lamp": lamp,
        "on": event.is_on,
        "brightness": event.brightness,
        "echo": item.fields.get("echo", False),
    }
    temperature = event.color_temperature
    if temperature and temperature.mirek_valid is not False and temperature.mirek:
        result["kelvin"] = round(1_000_000 / temperature.mirek)
    elif event.xy is not None:
        result["color"] = Color.from_xy(event.xy.x, event.xy.y).hex
    if isinstance(event, LightEvent):
        result["raw"] = event.model_dump(mode="json", exclude_none=True)
    return result
