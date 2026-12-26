from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

MINUTES_PER_DAY = 1440
_FULL_LIGHT_LASTS_AT_LEAST = 10

type PhaseId = str


class SunEvent(StrEnum):
    RISE = "rise"
    SET = "set"


@dataclass(frozen=True, slots=True)
class SunTimes:
    rise: float
    set: float


@dataclass(frozen=True, slots=True)
class Phase:
    id: PhaseId
    name: str
    start: float
    fade: float
    sun: SunEvent | None = None


@dataclass(frozen=True, slots=True)
class Light:
    brightness: float
    warmth: float
    color: str | None = field(default=None, kw_only=True)

    def towards(self, other: Light, share: float) -> Light:
        return Light(
            self.brightness + (other.brightness - self.brightness) * share,
            self.warmth + (other.warmth - self.warmth) * share,
        )


@dataclass(frozen=True, slots=True)
class RoomLight(Light):
    lamps: Mapping[str, Light] = field(default_factory=dict)
    hue_base: str | None = None
    absolute: bool = False
    dynamic: bool = False
    adaptive: bool = False

    def of(self, lamp_id: str) -> Light:
        return self.lamps.get(lamp_id, Light(self.brightness, self.warmth))


def light_at(
    minute: float, phases: Sequence[Phase], light_of: Callable[[PhaseId], Light]
) -> Light:
    index = min(
        range(len(phases)),
        key=lambda each: (minute - phases[each].start) % MINUTES_PER_DAY,
    )
    current, previous = phases[index], phases[index - 1]
    following = phases[(index + 1) % len(phases)]
    length = (following.start - current.start) % MINUTES_PER_DAY or MINUTES_PER_DAY
    fade = min(current.fade, length - _FULL_LIGHT_LASTS_AT_LEAST)
    since = (minute - current.start) % MINUTES_PER_DAY
    progress = min(1.0, since / fade) if fade > 0 else 1.0
    eased = progress * progress * (3 - 2 * progress)
    before: Light = light_of(previous.id)
    return before.towards(light_of(current.id), eased)
