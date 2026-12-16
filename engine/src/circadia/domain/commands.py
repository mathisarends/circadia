from dataclasses import dataclass

from .controls import Levels
from .lighting import ZoneChoice


@dataclass(frozen=True)
class Dim:
    """Warn before lights-out. Every lit lamp keeps this share of its brightness."""

    share: float = 0.4
    # Quick enough to be noticed, unlike the final fade.
    transition_seconds: float = 3


@dataclass(frozen=True)
class Undim:
    """Give the lamps back the brightness they had before the warning."""

    transition_seconds: float = 0.5


@dataclass(frozen=True)
class ApplyScene:
    scene: str
    transition_seconds: float = 0
    protected: frozenset[str] = frozenset()
    restore: frozenset[str] = frozenset()
    zones: tuple[ZoneChoice, ...] = ()
    only: frozenset[str] = frozenset()
    levels: Levels | None = None


@dataclass(frozen=True)
class TurnOff:
    transition_seconds: float = 0


@dataclass(frozen=True)
class RestoreManual:
    lights: frozenset[str]
    transition_seconds: float = 0


type LightCommand = ApplyScene | TurnOff | RestoreManual | Dim | Undim
