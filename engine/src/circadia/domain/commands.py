from dataclasses import dataclass

from circadia.domain.controls import Levels
from circadia.domain.lighting import ZoneChoice

WARNING_FADE_SECONDS = 3


@dataclass(frozen=True, slots=True)
class Dim:
    """Warn before lights-out. Every lit lamp keeps this share of its brightness."""

    share: float = 0.4
    # Quick enough to be noticed, unlike the final fade.
    transition_seconds: float = WARNING_FADE_SECONDS


@dataclass(frozen=True, slots=True)
class Undim:
    """Give the lamps back the brightness they had before the warning."""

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


@dataclass(frozen=True, slots=True)
class RestoreManual:
    lights: frozenset[str]
    transition_seconds: float = 0


type LightCommand = ApplyScene | TurnOff | RestoreManual | Dim | Undim
