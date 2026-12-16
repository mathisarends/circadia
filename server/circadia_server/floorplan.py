"""Where the rooms of a home lie, and where their lamps and sensors sit.

Plan coordinates are metres: x grows to the right, y grows downwards. Heights are
metres above the floor and directions are degrees clockwise from the top of the plan.
The geometry itself belongs to the editor. The plan only insists on what keeps it
consistent with the home: a lamp or sensor sits in the room it belongs to, once.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

_MIN_CORNERS = 3


class Fixture(StrEnum):
    CEILING = "ceiling"
    FLOOR = "floor"
    TABLE = "table"


@dataclass(frozen=True)
class Point:
    x: float
    y: float


@dataclass(frozen=True)
class PlacedLamp:
    id: str
    x: float
    y: float
    z: float
    facing: float = 0.0
    fixture: Fixture = Fixture.CEILING


@dataclass(frozen=True)
class PlacedSensor:
    id: str
    x: float
    y: float
    z: float
    facing: float = 0.0


type PlacedDevice = PlacedLamp | PlacedSensor


@dataclass(frozen=True)
class RoomDevices:
    """The lamps and sensors that the configuration gives a room, by name."""

    lamps: frozenset[str] = frozenset()
    sensors: frozenset[str] = frozenset()


@dataclass(frozen=True)
class FloorplanRoom:
    id: str
    name: str
    outline: tuple[Point, ...]
    devices: tuple[PlacedDevice, ...] = ()
    corridor: bool = False
    # Added by hand: a room that Circadia does not automate, so it carries no devices.
    extra: bool = False


class FloorplanRejected(ValueError):
    """A change would place a room or device where the home does not have it."""


@dataclass(frozen=True)
class FloorplanChanges:
    changed: tuple[FloorplanRoom, ...] = ()
    removed: tuple[str, ...] = ()


@dataclass(frozen=True)
class Floorplan:
    """The rooms in the order people arranged them."""

    rooms: tuple[FloorplanRoom, ...] = ()

    def put(self, room: FloorplanRoom, equipment: Mapping[str, RoomDevices]) -> "Floorplan":
        """Add the room or replace the one with its id, in place.

        `equipment` names the devices of every room the configuration automates.
        """
        _check(room, equipment)
        if all(existing.id != room.id for existing in self.rooms):
            return Floorplan((*self.rooms, room))
        return Floorplan(
            tuple(room if existing.id == room.id else existing for existing in self.rooms)
        )

    def remove(self, room: str) -> "Floorplan":
        """Drop the room. A room that is not in the plan leaves it unchanged."""
        return Floorplan(tuple(existing for existing in self.rooms if existing.id != room))

    def changes_since(self, earlier: "Floorplan") -> FloorplanChanges:
        before = {room.id: room for room in earlier.rooms}
        ids = {room.id for room in self.rooms}
        return FloorplanChanges(
            changed=tuple(room for room in self.rooms if before.get(room.id) != room),
            removed=tuple(room.id for room in earlier.rooms if room.id not in ids),
        )


def floorplan_of(rooms: Iterable[FloorplanRoom], equipment: Mapping[str, RoomDevices]) -> Floorplan:
    """Start over with these rooms, for instance from a new suggestion."""
    plan = Floorplan()
    for room in rooms:
        if any(existing.id == room.id for existing in plan.rooms):
            raise FloorplanRejected(f"The plan names {room.id} twice.")
        plan = plan.put(room, equipment)
    return plan


def _check(room: FloorplanRoom, equipment: Mapping[str, RoomDevices]) -> None:
    if len(set(room.outline)) < _MIN_CORNERS:
        raise FloorplanRejected(f"{room.id} needs at least {_MIN_CORNERS} corners.")
    devices = equipment.get(room.id)
    if devices is None:
        if not room.extra:
            raise FloorplanRejected(f"{room.id} is no room of the configuration.")
        if room.devices:
            raise FloorplanRejected(f"{room.id} was added by hand and has no lamps or sensors.")
        return
    if room.extra:
        raise FloorplanRejected(f"{room.id} is a room of the configuration, not one added by hand.")
    _check_devices(room, devices)


def _check_devices(room: FloorplanRoom, devices: RoomDevices) -> None:
    placed: set[tuple[type, str]] = set()
    for device in room.devices:
        known = devices.lamps if isinstance(device, PlacedLamp) else devices.sensors
        kind = "lamp" if isinstance(device, PlacedLamp) else "sensor"
        if device.id not in known:
            raise FloorplanRejected(f"{room.id} has no {kind} {device.id}.")
        if (type(device), device.id) in placed:
            raise FloorplanRejected(f"The {kind} {device.id} sits in {room.id} twice.")
        placed.add((type(device), device.id))
