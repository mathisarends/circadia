from collections.abc import Callable, Mapping
from datetime import date, datetime, time
from functools import lru_cache
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import sunrise, sunset

from circadia.config.home import Home, Location
from circadia.config.types import is_clock
from circadia.domain import scheduled_at

type Start = time | str
type _Daily[Value] = tuple[tuple[time, Value], ...]
type EntryClock = Callable[[time | datetime], str | None]


def phase_clock(home: Home) -> EntryClock:
    return entry_clock(_phases_by_start(home), home)


def phase_starts(home: Home, day: date) -> dict[str, time]:
    fixed, calendar = schedules(_phases_by_start(home), home)
    entries = fixed if calendar is None else calendar(day)
    return {phase: start for start, phase in entries}


def sun_times(home: Home, day: date) -> dict[str, time]:
    events: dict[Start, str] = {"sunrise": "sunrise", "sunset": "sunset"}
    _, calendar = schedules(events, home)
    return {} if calendar is None else {event: at for at, event in calendar(day)}


def _phases_by_start(home: Home) -> dict[Start, str]:
    return {start_of(settings.at): phase for phase, settings in home.phases.items()}


def start_of(text: str) -> Start:
    return time.fromisoformat(text) if is_clock(text) else text


def entry_clock(starts: Mapping[Start, str], home: Home) -> EntryClock:
    fixed, calendar = schedules(starts, home)

    def entry_at(local: time | datetime) -> str | None:
        return scheduled_at(local, fixed, calendar)

    return entry_at


def schedules[T](
    starts: Mapping[Start, T], home: Home
) -> tuple[_Daily[T], Callable[[date], _Daily[T]] | None]:
    ordered = sorted(
        (at, value) for at, value in starts.items() if isinstance(at, time)
    )
    fixed = tuple(ordered)
    location = home.location
    follows_sun = len(fixed) < len(starts)
    if not follows_sun or location is None:
        return fixed, None

    @lru_cache(maxsize=3)
    def schedule_on(day: date) -> _Daily[T]:
        return _solar_schedule(day, home.timezone, location, starts=starts)

    return fixed, schedule_on


def _solar_schedule[T](
    day: date, zone: str, location: Location, *, starts: Mapping[Start, T]
) -> _Daily[T]:
    observer = Observer(location.latitude, location.longitude)
    result = {}
    for start, value in starts.items():
        if isinstance(start, time):
            result[start] = value
            continue
        event = sunrise if start == "sunrise" else sunset
        try:
            at = event(observer, date=day, tzinfo=ZoneInfo(zone)).time()
            result[at.replace(microsecond=0)] = value
        except ValueError:
            continue
    return tuple(sorted(result.items()))
