from collections.abc import Callable, Mapping
from datetime import date, time
from functools import lru_cache
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import sunrise, sunset

from circadia.config.home import Home, Location
from circadia.domain import Schedule

type Start = time | str


def schedules(
    starts: Mapping[Start, str], home: Home
) -> tuple[Schedule, Callable[[date], Schedule] | None]:
    ordered = sorted((at, value) for at, value in starts.items() if isinstance(at, time))
    fixed = tuple(ordered)
    location = home.location
    follows_sun = len(fixed) < len(starts)
    if not follows_sun or location is None:
        return fixed, None

    @lru_cache(maxsize=3)
    def schedule_on(day: date) -> Schedule:
        return _solar_schedule(day, home.timezone, location, starts)

    return fixed, schedule_on


def _solar_schedule(
    day: date, zone: str, location: Location, starts: Mapping[Start, str]
) -> Schedule:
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
