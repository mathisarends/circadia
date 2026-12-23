from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class SunEvent(StrEnum):
    RISE = "rise"
    SET = "set"


@dataclass(frozen=True, slots=True)
class Phase:
    id: str
    name: str
    start: float
    fade: float
    sun: SunEvent | None = None


@dataclass(frozen=True, slots=True)
class Light:
    brightness: float
    warmth: float


@dataclass(frozen=True, slots=True)
class RoomLight(Light):
    lamps: Mapping[str, Light] = field(default_factory=dict)
