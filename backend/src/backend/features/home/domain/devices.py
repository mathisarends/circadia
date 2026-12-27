from dataclasses import dataclass
from enum import StrEnum

from .ids import LampId, RoomId, SensorId


class LampKind(StrEnum):
    CEILING = "ceiling"
    TABLE = "table"
    FLOOR = "floor"


@dataclass(frozen=True, slots=True)
class Lamp:
    id: LampId
    name: str
    room_id: RoomId
    kind: LampKind
    x: float
    z: float


@dataclass(frozen=True, slots=True)
class Sensor:
    id: SensorId
    name: str
    room_id: RoomId | None
    x: float
    y: float
    z: float
    nx: float
    nz: float
    at_door: bool = False


type Device = Lamp | Sensor
