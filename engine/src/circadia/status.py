"""Room and lamp reports for local history."""

from dataclasses import dataclass
from datetime import datetime

from circadia.domain import ScheduledChange


@dataclass(frozen=True, slots=True)
class LampReport:
    """A change that Hue reported. None leaves a value as it was.

    A lamp shows either a white temperature or a color, so one replaces the other.
    """

    on: bool | None = None
    brightness: float | None = None
    kelvin: int | None = None
    color: str | None = None


@dataclass(frozen=True, slots=True)
class RoomStatus:
    """What the engine last published about a room, with lamps and sensors by name."""

    reason: str
    observed_at: datetime | None = None
    occupied: bool | None = None
    light_on: bool | None = None
    scene: str | None = None
    mode: str | None = None
    lux: float | None = None
    manual_override: bool = False
    off_at: datetime | None = None
    automatic_scenes_paused_until: datetime | None = None
    active_sensors: tuple[str, ...] = ()
    unreachable_lamps: frozenset[str] = frozenset()
    next_change: ScheduledChange | None = None
