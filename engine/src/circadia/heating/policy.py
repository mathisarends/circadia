from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

type Schedule = tuple[tuple[time, float], ...]


@dataclass(frozen=True, slots=True)
class Policy:
    thermostats: frozenset[str]
    schedule: Schedule
    away_temperature: float | None
    away_after_seconds: float
    manual_seconds: float | None
    lower_early_seconds: float = 0
    calendar: Callable[[date], Schedule] | None = None
    window_detection: bool = False
    room_sensor: str | None = None

    def schedule_on(self, day: date) -> Schedule:
        return self.schedule if self.calendar is None else self.calendar(day)

    def current_entry(self, local: datetime) -> tuple[datetime, float]:
        day = local.date()
        for start, temperature in reversed(self.schedule_on(day)):
            if start <= local.time():
                return datetime.combine(day, start, tzinfo=local.tzinfo), temperature
        day -= timedelta(days=1)
        start, temperature = self.schedule_on(day)[-1]
        return datetime.combine(day, start, tzinfo=local.tzinfo), temperature

    def temperature_at(self, local: datetime) -> float:
        return self.current_entry(local)[1]

    def next_change(self, local: datetime) -> tuple[datetime, float] | None:
        current = self.temperature_at(local)
        for day in (local.date(), local.date() + timedelta(days=1)):
            for start, temperature in self.schedule_on(day):
                at = datetime.combine(day, start, tzinfo=local.tzinfo)
                if at > local and temperature != current:
                    return at, temperature
        return None


def seconds_between(start: datetime, end: datetime) -> float:
    return (end.astimezone(UTC) - start.astimezone(UTC)).total_seconds()
