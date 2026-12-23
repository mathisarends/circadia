from dataclasses import dataclass
from enum import StrEnum


class LampKind(StrEnum):
    CEILING = "ceiling"
    TABLE = "table"
    FLOOR = "floor"


@dataclass(frozen=True, slots=True)
class Lamp:
    id: str
    name: str
    kind: LampKind
    x: float
    z: float


@dataclass(frozen=True, slots=True)
class Sensor:
    id: str
    name: str
    battery: float
    x: float
    y: float
    z: float
    nx: float
    nz: float
    at_door: bool = False


type Device = Lamp | Sensor
