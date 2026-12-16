"""One live picture of the home, shared by every screen that looks at it.

Every change gets the next number. A screen that misses a number, because it
reconnected or fell behind, takes a new snapshot and continues from there.
"""

import asyncio
from collections.abc import AsyncIterator, Iterable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Literal

from circadia.application import Clock
from circadia.domain import (
    SensorAvailabilityEvent,
    SensorReportEvent,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.status import LampReport, RoomStatus
from circadia_server.floorplan import Floorplan, FloorplanRoom
from circadia_server.status import LampStatus, SensorStatus

# Changes a screen may fall behind by. It notices the dropped ones by their numbers.
_PENDING_CHANGES = 1024


type Detects = Literal["motion", "presence", "daylight"]


@dataclass(frozen=True)
class SensorInfo:
    id: str
    detects: Detects


@dataclass(frozen=True)
class RoomInfo:
    """A room that the configuration automates, with the names people use for it."""

    id: str
    name: str
    lamps: tuple[str, ...] = ()
    sensors: tuple[SensorInfo, ...] = ()
    scenes: tuple[str, ...] = ()
    modes: tuple[str, ...] = ()


@dataclass(frozen=True)
class RoomSnapshot:
    info: RoomInfo
    lamps: Mapping[str, LampStatus]
    sensors: Mapping[str, SensorStatus]
    status: RoomStatus | None


@dataclass(frozen=True)
class Snapshot:
    """Everything at once. The next change carries the number after `seq`."""

    seq: int
    rooms: tuple[RoomSnapshot, ...]
    floorplan: Floorplan


@dataclass(frozen=True)
class LampChanged:
    seq: int
    room: str
    lamp: str
    status: LampStatus


@dataclass(frozen=True)
class SensorChanged:
    seq: int
    room: str
    sensor: str
    status: SensorStatus


@dataclass(frozen=True)
class RoomChanged:
    seq: int
    room: str
    status: RoomStatus


@dataclass(frozen=True)
class FloorplanChanged:
    seq: int
    room: FloorplanRoom


@dataclass(frozen=True)
class FloorplanRemoved:
    seq: int
    room: str


type Change = LampChanged | SensorChanged | RoomChanged | FloorplanChanged | FloorplanRemoved
type SensorEvent = SensorReportEvent | SensorAvailabilityEvent | ZigbeeBridgeAvailabilityEvent


class HomeView:
    """Collect what the lamps, sensors and engine report, and pass every change on.

    Reports arrive by name from the configuration. Names it does not know are ignored.
    """

    def __init__(self, rooms: Iterable[RoomInfo], floorplan: Floorplan, clock: Clock) -> None:
        self._rooms = {room.id: room for room in rooms}
        self._floorplan = floorplan
        self._clock = clock
        self._lamps: dict[tuple[str, str], LampStatus] = {}
        self._sensors: dict[tuple[str, str], SensorStatus] = {}
        for room in self._rooms.values():
            self._lamps.update({(room.id, lamp): LampStatus() for lamp in room.lamps})
            self._sensors.update({(room.id, sensor.id): SensorStatus() for sensor in room.sensors})
        self._statuses: dict[str, RoomStatus] = {}
        self._seq = 0
        self._screens: list[asyncio.Queue[Change]] = []

    @property
    def rooms(self) -> tuple[RoomInfo, ...]:
        return tuple(self._rooms.values())

    @property
    def floorplan(self) -> Floorplan:
        return self._floorplan

    def snapshot(self) -> Snapshot:
        return Snapshot(
            seq=self._seq,
            rooms=tuple(self._room_snapshot(room) for room in self._rooms.values()),
            floorplan=self._floorplan,
        )

    async def changes(self) -> AsyncIterator[Change]:
        """Pass on every change from the first read on, until the reader stops."""
        screen: asyncio.Queue[Change] = asyncio.Queue(maxsize=_PENDING_CHANGES)
        self._screens.append(screen)
        try:
            while True:
                yield await screen.get()
        finally:
            self._screens.remove(screen)

    def report_lamp(self, room: str, lamp: str, report: LampReport) -> None:
        current = self._lamps.get((room, lamp))
        if current is not None:
            self._set_lamp(room, lamp, current.reported(report))

    def report_sensor(self, room: str, event: SensorEvent) -> None:
        match event:
            case ZigbeeBridgeAvailabilityEvent(online=False):
                # Without the bridge no sensor can report, whatever it said last.
                for key, current in tuple(self._sensors.items()):
                    if key[0] == room:
                        self._set_sensor(room, key[1], replace(current, online=False))
            case SensorAvailabilityEvent(sensor=sensor, online=online):
                current = self._sensors.get((room, sensor))
                if current is not None:
                    self._set_sensor(room, sensor, replace(current, online=online))
            case SensorReportEvent(sensor=sensor):
                current = self._sensors.get((room, sensor))
                if current is not None:
                    self._set_sensor(room, sensor, current.reported(event, self._clock.local()))

    def report_room(self, room: str, status: RoomStatus) -> None:
        info = self._rooms.get(room)
        if info is None:
            return
        if self._statuses.get(room) != status:
            self._statuses[room] = status
            self._publish(RoomChanged(self._next(), room, status))
        for lamp in info.lamps:
            reachable = lamp not in status.unreachable_lamps
            self._set_lamp(room, lamp, replace(self._lamps[room, lamp], reachable=reachable))

    def show_floorplan(self, plan: Floorplan) -> None:
        changes = plan.changes_since(self._floorplan)
        self._floorplan = plan
        for room in changes.changed:
            self._publish(FloorplanChanged(self._next(), room))
        for removed in changes.removed:
            self._publish(FloorplanRemoved(self._next(), removed))

    def _room_snapshot(self, room: RoomInfo) -> RoomSnapshot:
        return RoomSnapshot(
            info=room,
            lamps=MappingProxyType({lamp: self._lamps[room.id, lamp] for lamp in room.lamps}),
            sensors=MappingProxyType(
                {sensor.id: self._sensors[room.id, sensor.id] for sensor in room.sensors}
            ),
            status=self._statuses.get(room.id),
        )

    def _set_lamp(self, room: str, lamp: str, status: LampStatus) -> None:
        if self._lamps[room, lamp] != status:
            self._lamps[room, lamp] = status
            self._publish(LampChanged(self._next(), room, lamp, status))

    def _set_sensor(self, room: str, sensor: str, status: SensorStatus) -> None:
        if self._sensors[room, sensor] != status:
            self._sensors[room, sensor] = status
            self._publish(SensorChanged(self._next(), room, sensor, status))

    def _next(self) -> int:
        self._seq += 1
        return self._seq

    def _publish(self, change: Change) -> None:
        for screen in self._screens:
            if screen.full():
                # The screen sees the gap in the numbers and takes a new snapshot.
                screen.get_nowait()
            screen.put_nowait(change)
