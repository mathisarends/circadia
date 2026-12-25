from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, time

from circadia.domain.climate import ClimatePlan
from circadia.domain.controls import AdaptivePlan, Levels, Source

_MIRED = 1_000_000


@dataclass(frozen=True, slots=True)
class WakeUp:
    phase: str
    ramp_seconds: float
    white_scenes: tuple[tuple[str, Levels], ...] = ()

    def blend(self, night: str, scene: str, elapsed_seconds: float) -> Levels | None:
        white = dict(self.white_scenes)
        start, end = white.get(night), white.get(scene)
        if start is None or end is None or start.brightness >= end.brightness:
            return None
        share = max(0.0, min(1.0, elapsed_seconds / self.ramp_seconds))
        brightness = start.brightness + (end.brightness - start.brightness) * share
        start_mired, end_mired = _MIRED / start.kelvin, _MIRED / end.kelvin
        mired = start_mired + (end_mired - start_mired) * share
        return Levels(round(brightness, 1), round(_MIRED / mired))


@dataclass(frozen=True, slots=True)
class Waking:
    night: str | None = None
    since: float | None = None
    fading: bool = False

    def observe(
        self, plan: WakeUp, phase: str | None, scene: str, now: float, *, occupied: bool
    ) -> Waking:
        if phase != plan.phase:
            return Waking(night=scene)
        ramp_started = self.since is not None
        if self.night is None or ramp_started or not occupied:
            return self
        return replace(self, since=now)

    def levels(self, plan: WakeUp, scene: str, now: float) -> Levels | None:
        if (
            self.night is None
            or self.since is None
            or now - self.since >= plan.ramp_seconds
        ):
            return None
        return plan.blend(self.night, scene, now - self.since)

    def remaining_seconds(self, plan: WakeUp, now: float) -> float:
        return plan.ramp_seconds - (
            now - (self.since if self.since is not None else now)
        )


@dataclass(frozen=True, slots=True)
class ZoneRule:
    name: str
    sensors: frozenset[str]
    lights: tuple[str, ...]
    scene: str
    dwell_seconds: float
    phases: frozenset[str]

    def covers(self, other: ZoneRule) -> bool:
        same_spot = self.sensors == other.sensors
        same_lights = set(self.lights).issuperset(other.lights)
        starts_first = self.dwell_seconds <= other.dwell_seconds
        always_active = starts_first and self._covers_phases(other.phases)
        return same_spot and same_lights and always_active

    def _covers_phases(self, phases: frozenset[str]) -> bool:
        if not self.phases:
            return True
        return bool(phases) and self.phases >= phases


@dataclass(frozen=True, slots=True)
class RoomRules:
    zones: tuple[ZoneRule, ...] = ()
    sources: tuple[Source, ...] = ()
    adaptive: AdaptivePlan | None = None
    phase_at: Callable[[time | datetime], str | None] | None = None
    wake_up: WakeUp | None = None
    climate: ClimatePlan | None = None


@dataclass(frozen=True, slots=True)
class ZoneChoice:
    light: str
    rule: str
    scene: str


@dataclass(frozen=True, slots=True)
class ZoneState:
    since: tuple[tuple[frozenset[str], float], ...] = ()
    motion_until: tuple[tuple[str, float], ...] = ()
    applied: tuple[ZoneChoice, ...] = ()

    def observe(
        self,
        rules: tuple[ZoneRule, ...],
        readings: Mapping[str, bool],
        presence: frozenset[str],
        now: float,
        *,
        motion: tuple[str, float] | None,
    ) -> ZoneState:
        deadlines = {
            key: end
            for key, end in self.motion_until
            if end > now and readings.get(key)
        }
        if motion is not None:
            sensor, deadline = motion
            deadlines[sensor] = deadline
        active = {key for key in presence if readings.get(key)} | deadlines.keys()
        previous = dict(self.since)
        occupied = {}
        for rule in rules:
            if not rule.sensors.isdisjoint(active):
                occupied[rule.sensors] = previous.get(rule.sensors, now)
        return replace(
            self, since=tuple(occupied.items()), motion_until=tuple(deadlines.items())
        )

    def select(
        self, plan: RoomRules, now: float, local: time | datetime
    ) -> tuple[ZoneChoice, ...]:
        since = dict(self.since)
        phase = plan.phase_at(local) if plan.phase_at else None
        winners = {}
        for rule in plan.zones:
            start = since.get(rule.sensors)
            if start is None or now - start < rule.dwell_seconds:
                continue
            if rule.phases and phase not in rule.phases:
                continue
            for light in rule.lights:
                winners.setdefault(light, ZoneChoice(light, rule.name, rule.scene))
        return tuple(winners[key] for key in sorted(winners))

    def changed_lights(self, choices: tuple[ZoneChoice, ...]) -> frozenset[str]:
        return frozenset(
            item.light for item in set(self.applied).symmetric_difference(choices)
        )
