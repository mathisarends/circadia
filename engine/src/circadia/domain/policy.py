from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import NamedTuple

from circadia.domain.lighting import RoomRules

OFF = "off"
HANDS_OFF = "manual"


type Schedule = tuple[tuple[time, str], ...]


def scheduled_at(
    local: time | datetime, fixed: Schedule, calendar: Callable[[date], Schedule] | None
) -> str | None:
    """Resolve a phase or scene, carrying yesterday's last solar event across midnight."""
    schedule = fixed
    if isinstance(local, datetime):
        if calendar:
            day = local.date()
            schedule = calendar(day)
            if not schedule or local.time() < schedule[0][0]:
                previous = calendar(day - timedelta(days=1))
                return previous[-1][1] if previous else None
        local = local.time()
    if not schedule:
        return None
    return next((name for start, name in reversed(schedule) if start <= local), schedule[-1][1])


@dataclass(frozen=True, slots=True)
class Transitions:
    enter_seconds: float = 0
    leave_seconds: float = 0
    phase_seconds: float = 0
    warn_seconds: float = 0
    # Already so dark that these scenes only fade out.
    unwarned_scenes: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ScheduledChange:
    at: datetime
    scene: str


@dataclass(frozen=True, slots=True)
class Daylight:
    sensor: str | None = None
    max_age_seconds: float = 300
    hysteresis_lux: float = 0


class ModeScene(NamedTuple):
    mode: str
    scene: str


@dataclass(frozen=True, slots=True)
class Policy:
    sensors: frozenset[str]
    presence: frozenset[str]
    vacancy_timeout_seconds: float
    scene_pause_seconds: float
    daylight: float | None
    schedule: Schedule
    ambient: Daylight = Daylight()
    transitions: Transitions = Transitions()
    manual_seconds: float | None = None
    modes: tuple[ModeScene, ...] = ()
    calendar: Callable[[date], Schedule] | None = None
    lights: tuple[str, ...] = ()
    rules: RoomRules = RoomRules()

    def schedule_on(self, day: date) -> Schedule:
        return self.schedule if self.calendar is None else self.calendar(day)

    def scene_at(self, local: time | datetime) -> str:
        scene = scheduled_at(local, self.schedule, self.calendar)
        if scene is None:
            raise ValueError("A room schedule needs a fixed start")
        return scene

    def next_change(self, local: datetime) -> ScheduledChange | None:
        """The next start, today or tomorrow, that brings another scene than the current one."""
        current = self.scene_at(local)
        for day in (local.date(), local.date() + timedelta(days=1)):
            for start, scene in self.schedule_on(day):
                change = datetime.combine(day, start, tzinfo=local.tzinfo)
                if change > local and scene != current:
                    return ScheduledChange(change, scene)
        return None
