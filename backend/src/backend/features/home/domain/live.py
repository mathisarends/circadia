from collections.abc import Mapping
from dataclasses import dataclass

from .devices import LampId, SensorId
from .home import Home
from .light import Light


@dataclass(frozen=True, slots=True)
class LampState:
    id: LampId
    is_on: bool
    light: Light


@dataclass(frozen=True, slots=True)
class SensorState:
    id: SensorId
    is_active: bool
    battery: float


@dataclass(frozen=True, slots=True)
class HomeSnapshot:
    minute: float
    home: Home
    lamps: Mapping[LampId, LampState]
    sensors: Mapping[SensorId, SensorState]


type HomeEvent = HomeSnapshot | Home | LampState | SensorState
