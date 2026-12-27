from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import NamedTuple

from .devices import Device, Lamp, Sensor
from .ids import RoomId
from .light import PhaseId, RoomLight


class Point(NamedTuple):
    x: float
    z: float


class ViewAngle(NamedTuple):
    azimuth: float
    elevation: float


class RoomType(StrEnum):
    BUERO = "buero"
    FLUR = "flur"
    SCHLAFEN = "schlafen"
    WOHNEN = "wohnen"


@dataclass(frozen=True, slots=True)
class Door:
    id: str
    x: float
    z: float
    horizontal: bool
    width: float


@dataclass(frozen=True, slots=True)
class Floor:
    x: float
    z: float
    width: float
    depth: float
    shape: tuple[Point, ...] | None


@dataclass(frozen=True, slots=True)
class WaitingRoom:
    id: RoomId
    name: str
    hold_seconds: float
    applied: Mapping[PhaseId, RoomLight]
    hue_scenes: Mapping[str, str] = field(default_factory=dict)
    can_adapt: bool = False


@dataclass(frozen=True, slots=True)
class Room(Floor):
    id: RoomId
    name: str
    type: RoomType
    view_angle: ViewAngle
    hold_seconds: float
    lamps: tuple[Lamp, ...]
    sensors: tuple[Sensor, ...]
    applied: Mapping[PhaseId, RoomLight]
    wants_door: bool
    hue_scenes: Mapping[str, str] = field(default_factory=dict)
    can_adapt: bool = False

    @property
    def devices(self) -> tuple[Device, ...]:
        return (*self.lamps, *self.sensors)
