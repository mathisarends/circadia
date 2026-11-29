"""Synchronous room policy. Elapsed time is monotonic seconds."""

from dataclasses import dataclass, field, replace
from datetime import time
from typing import Literal


@dataclass(frozen=True)
class Policy:
    sensors: frozenset[str]
    presence: frozenset[str]
    timeout: float
    override_timeout: float
    daylight: float
    schedule: tuple[tuple[time, str], ...]

    def scene_at(self, local: time) -> str:
        return next(
            (name for start, name in reversed(self.schedule) if start <= local),
            self.schedule[-1][1],
        )


@dataclass(frozen=True)
class Report:
    sensor: str
    active: bool | None
    lux: float | None = None
    battery: float | None = None


@dataclass(frozen=True)
class Availability:
    sensor: str | None  # None denotes the bridge.
    online: bool


@dataclass(frozen=True)
class Manual:
    on: bool | None = None


@dataclass(frozen=True)
class Intent:
    kind: Literal["scene", "set_override", "clear_override"]
    scene: str | None = None


@dataclass(frozen=True)
class Tick:
    """Check scheduled scenes and elapsed deadlines."""


type Event = Report | Availability | Manual | Intent | Tick


@dataclass(frozen=True)
class Command:
    scene: str | None  # None switches off.


@dataclass(frozen=True)
class State:
    bridge: bool = False
    online: frozenset[str] = frozenset()
    readings: dict[str, bool] = field(default_factory=dict)
    lux: float | None = None
    battery: dict[str, float] = field(default_factory=dict)
    occupied: bool | None = None
    light_on: bool | None = None
    scene: str | None = None
    scheduled: str | None = None
    off_at: float | None = None
    override_until: float | None = None
    retry_at: float | None = None


def available(policy: Policy, state: State) -> bool:
    return state.bridge and policy.sensors <= state.online


def _availability(state: State, event: Availability) -> State:
    if event.sensor is None:
        if event.online:
            return replace(state, bridge=True)
        return replace(
            state,
            bridge=False,
            online=frozenset(),
            readings={},
            off_at=None,
            occupied=None,
            lux=None,
        )
    if event.online:
        return replace(state, online=state.online | {event.sensor})
    return replace(
        state,
        online=state.online - {event.sensor},
        readings={},
        off_at=None,
        occupied=None,
        lux=None,
    )


type Decision = tuple[State, Command | None]


def _report(policy: Policy, state: State, report: Report, now: float, scene: str) -> Decision:
    if report.sensor not in state.online or not state.bridge:
        return state, None
    if report.lux is not None:
        state = replace(state, lux=report.lux)
    if report.battery is not None:
        state = replace(state, battery={**state.battery, report.sensor: report.battery})
    if report.active is None:
        return state, None
    readings = {**state.readings, report.sensor: report.active}
    state = replace(state, readings=readings)
    if not available(policy, state):
        return state, None
    held = any(readings.get(sensor) for sensor in policy.presence)
    if report.active or held:
        expires = None if held or not policy.presence <= readings.keys() else now + policy.timeout
        state = replace(state, occupied=True, off_at=expires)
        if state.light_on or state.override_until is not None:
            return state, None
        if state.lux is not None and state.lux >= policy.daylight:
            return state, None
        return replace(state, scheduled=scene), Command(scene)
    if policy.presence <= readings.keys() and state.off_at is None and state.occupied is not False:
        state = replace(state, off_at=now + policy.timeout)
    return state, None


def _tick(policy: Policy, state: State, now: float, scene: str) -> Decision:
    if state.off_at is not None and now >= state.off_at:
        empty = replace(state, occupied=False, off_at=None, override_until=None)
        return empty, Command(None) if state.light_on is not False else None
    if not state.occupied or state.override_until is not None:
        return state, None
    if state.retry_at is not None and now < state.retry_at:
        return state, None
    if state.light_on and state.scheduled != scene:
        return replace(state, scheduled=scene), Command(scene)
    if not state.light_on and (state.lux is None or state.lux < policy.daylight):
        return replace(state, scheduled=scene), Command(scene)
    return state, None


def decide(policy: Policy, state: State, event: Event, now: float, local: time) -> Decision:
    """Return observations and an optional write. Commit light state only on success."""
    scene = policy.scene_at(local)
    if state.override_until is not None and now >= state.override_until:
        state = replace(state, override_until=None)
    match event:
        case Availability():
            return _availability(state, event), None
        case Manual(on):
            return replace(
                state,
                light_on=state.light_on if on is None else on,
                scene=None,
                scheduled=None,
                override_until=now + policy.override_timeout,
            ), None
        case Intent(kind="set_override"):
            return replace(state, override_until=now + policy.override_timeout), None
        case Intent(kind="clear_override"):
            return replace(state, override_until=None), None
        case Intent(kind="scene", scene=requested):
            if requested and available(policy, state):
                return replace(state, scheduled=scene), Command(requested)
        case Report():
            return _report(policy, state, event, now, scene)
        case Tick() if available(policy, state):
            return _tick(policy, state, now, scene)
    return state, None
