from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from math import exp
from typing import NamedTuple

from circadia.domain.events import AirReportEvent

INDOOR_MAX_AGE = 4500
OUTDOOR_MAX_AGE = 2700


class WeatherSite(NamedTuple):
    latitude: float
    longitude: float


@dataclass(frozen=True, slots=True)
class ClimatePlan:
    sensor: str
    location: WeatherSite | None = None
    above: float = 60
    below: float = 55
    after: float = 600
    remind_after: float = 3600
    margin: float = 1


@dataclass(frozen=True, slots=True)
class Sample:
    value: float
    at: float


@dataclass(frozen=True, slots=True)
class Air:
    temperature: Sample | None = None
    humidity: Sample | None = None

    def observe(self, event: AirReportEvent, now: float, limit: float) -> Air:
        def update(
            old: Sample | None, value: float | None, age: float
        ) -> Sample | None:
            at = now - age
            if value is None or not 0 <= age < limit:
                return old
            if old and old.at > at:
                return old
            return Sample(value, at)

        return Air(
            update(self.temperature, event.temperature, event.temperature_age),
            update(self.humidity, event.humidity, event.humidity_age),
        )

    def fresh(self, now: float, limit: float) -> Air:
        def keep(sample: Sample | None) -> Sample | None:
            return sample if sample and now - sample.at < limit else None

        return Air(keep(self.temperature), keep(self.humidity))

    @property
    def absolute(self) -> float | None:
        if self.temperature is None or self.humidity is None:
            return None
        celsius = self.temperature.value
        saturation = 6.112 * exp(17.62 * celsius / (243.12 + celsius))
        return 216.7 * saturation * self.humidity.value / 100 / (273.15 + celsius)


class Advice(StrEnum):
    UNKNOWN = "unknown"
    NORMAL = "normal"
    WAIT = "wait"
    OUTSIDE_HUMID = "outside_humid"
    VENTILATE = "ventilate"
    AIRING = "airing"


@dataclass(frozen=True, slots=True)
class Pulse:
    at: float
    step: int = 0
    daylight_scene: str | None = None


@dataclass(frozen=True, slots=True)
class RoomClimate:
    inside: Air = Air()
    outside: Air = Air()
    high_since: float | None = None
    due: bool = False
    next_hint: float = 0
    airing: bool = False
    pulse: Pulse | None = None

    def refresh(
        self, plan: ClimatePlan, now: float, report: AirReportEvent | None
    ) -> RoomClimate:
        inside = self.inside.fresh(now, INDOOR_MAX_AGE)
        outside = self.outside.fresh(now, OUTDOOR_MAX_AGE)
        since = self.high_since if inside.humidity else None
        due = self.due and since is not None
        if report is not None:
            if report.sensor == plan.sensor:
                inside = inside.observe(report, now, INDOOR_MAX_AGE)
            elif report.sensor is None and plan.location:
                outside = outside.observe(report, now, OUTDOOR_MAX_AGE)
        humidity = inside.humidity
        if humidity is None or humidity.value <= plan.below:
            since, due = None, False
        elif humidity.value > plan.above:
            if since is None:
                since = humidity.at
            due = now - since >= plan.after
        elif not due:
            since = None
        return replace(
            self,
            inside=inside,
            outside=outside,
            high_since=since,
            due=due,
            next_hint=self.next_hint if since is not None else 0,
        )

    def advice(self, plan: ClimatePlan) -> Advice:
        if self.airing:
            return Advice.AIRING
        indoor = self.inside.absolute
        if indoor is None or plan.location is None:
            return Advice.UNKNOWN
        if not self.due:
            return Advice.NORMAL if self.high_since is None else Advice.WAIT
        outdoor = self.outside.absolute
        if outdoor is None:
            return Advice.UNKNOWN
        if indoor - outdoor < plan.margin:
            return Advice.OUTSIDE_HUMID
        return Advice.VENTILATE
