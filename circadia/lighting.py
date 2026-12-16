"""Resolve competing zone rules per lamp, using only observations from this visit."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, time

from circadia.controls import AdaptivePlan, Levels, Source

_MIRED = 1_000_000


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
class WakeUp:
    """Begin the first visit of a phase with the light of the night and brighten it slowly."""

    phase: str
    ramp_seconds: float
    # The scenes that give every lit lamp the same white light. Only they can blend.
    levels: tuple[tuple[str, Levels], ...] = ()

    def blend(self, night: str, scene: str, elapsed_seconds: float) -> Levels | None:
        """The light on the way from the night's scene to the scheduled one, if it brightens."""
        known = dict(self.levels)
        start, end = known.get(night), known.get(scene)
        if start is None or end is None or start.brightness >= end.brightness:
            return None
        share = max(0.0, min(1.0, elapsed_seconds / self.ramp_seconds))
        brightness = start.brightness + (end.brightness - start.brightness) * share
        # Equal steps in mired look equally large.
        mired = _MIRED / start.kelvin + (_MIRED / end.kelvin - _MIRED / start.kelvin) * share
        return Levels(round(brightness, 1), round(_MIRED / mired))


@dataclass(frozen=True)
class Waking:
    """How far a room is between the night and the end of its wake-up ramp."""

    # The scene before the phase began, until the ramp of the first visit is over.
    night: str | None = None
    # When the first visit of the phase began the ramp.
    since: float | None = None
    # The bridge already fades the lamps to the scene for the rest of the ramp.
    fading: bool = False

    def observe(
        self, plan: WakeUp, phase: str | None, scene: str, occupied: bool, now: float
    ) -> "Waking":
        """Remember the scene of the night until the first visit of the phase begins the ramp."""
        if phase != plan.phase:
            return Waking(night=scene)
        if self.night is None or self.since is not None or not occupied:
            # Without a night to start from, as after a restart, the phase keeps its light.
            return self
        return replace(self, since=now)

    def levels(self, plan: WakeUp, scene: str, now: float) -> Levels | None:
        """The light that the ramp has reached, or None once it is over."""
        if self.night is None or self.since is None or now - self.since >= plan.ramp_seconds:
            return None
        return plan.blend(self.night, scene, now - self.since)

    def remaining_seconds(self, plan: WakeUp, now: float) -> float:
        return plan.ramp_seconds - (now - (self.since if self.since is not None else now))


@dataclass(frozen=True)
class ZoneRule:
    name: str
    sensors: frozenset[str]
    lights: tuple[str, ...]
    scene: str
    dwell_seconds: float
    phases: frozenset[str]

    def covers(self, other: "ZoneRule") -> bool:
        """Whether this rule also applies to every lamp whenever the other one does."""
        return (
            self.sensors == other.sensors
            and self.dwell_seconds <= other.dwell_seconds
            and set(self.lights).issuperset(other.lights)
            and (not self.phases or (bool(other.phases) and self.phases >= other.phases))
        )


@dataclass(frozen=True)
class RoomRules:
    zones: tuple[ZoneRule, ...] = ()
    sources: tuple[Source, ...] = ()
    adaptive: AdaptivePlan | None = None
    phase_at: Callable[[time | datetime], str | None] | None = None
    wake_up: WakeUp | None = None


@dataclass(frozen=True)
class ZoneChoice:
    light: str
    rule: str
    scene: str


@dataclass(frozen=True)
class ZoneState:
    # Dwell belongs to the detector group. Renaming a rule can preserve it,
    # but rebinding a zone to different detectors must start a fresh interval.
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
    ) -> "ZoneState":
        # PIRs that only send positive edges cannot keep a zone occupied forever.
        deadlines = {key: end for key, end in self.motion_until if end > now and readings.get(key)}
        if motion is not None:
            sensor, deadline = motion
            deadlines[sensor] = deadline
        active = {key for key in presence if readings.get(key)} | deadlines.keys()
        previous = dict(self.since)
        occupied = {}
        for rule in rules:
            if not rule.sensors.isdisjoint(active):
                occupied[rule.sensors] = previous.get(rule.sensors, now)
        return replace(self, since=tuple(occupied.items()), motion_until=tuple(deadlines.items()))

    def select(self, plan: RoomRules, now: float, local: time | datetime) -> tuple[ZoneChoice, ...]:
        """The first matching rule of the plan wins for each lamp."""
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
        return frozenset(item.light for item in set(self.applied).symmetric_difference(choices))
