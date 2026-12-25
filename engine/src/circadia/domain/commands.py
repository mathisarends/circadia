from dataclasses import dataclass

from circadia.domain.controls import Levels
from circadia.domain.lighting import ZoneChoice

WARNING_FADE_SECONDS = 3


@dataclass(frozen=True, slots=True)
class Dim:
    brightness_share: float = 0.4
    transition_seconds: float = WARNING_FADE_SECONDS


@dataclass(frozen=True, slots=True)
class Undim:
    transition_seconds: float = 0.5


@dataclass(frozen=True, slots=True)
class ApplyScene:
    scene: str
    transition_seconds: float = 0
    protected: frozenset[str] = frozenset()
    restore: frozenset[str] = frozenset()
    zones: tuple[ZoneChoice, ...] = ()
    only: frozenset[str] = frozenset()
    levels: Levels | None = None


@dataclass(frozen=True, slots=True)
class TurnOff:
    transition_seconds: float = 0
    temporary: bool = False


@dataclass(frozen=True, slots=True)
class RestoreManual:
    lights: frozenset[str]
    transition_seconds: float = 0


type LightCommand = ApplyScene | TurnOff | RestoreManual | Dim | Undim
