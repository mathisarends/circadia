from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import NamedTuple

from backend.features.home.domain.devices import Device, Lamp, Sensor
from backend.features.home.domain.light import RoomLight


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
class Room(Floor):
    id: str
    name: str
    type: RoomType
    view_angle: ViewAngle
    hold_seconds: float
    lamps: tuple[Lamp, ...]
    sensors: tuple[Sensor, ...]
    applied: Mapping[str, RoomLight]
    wants_door: bool

    @property
    def devices(self) -> tuple[Device, ...]:
        return (*self.lamps, *self.sensors)
