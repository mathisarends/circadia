"""Synchronous room policy. Elapsed time is monotonic seconds."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Literal

_SCENE_REQUEST_LIFETIME_SECONDS = 60
LIGHT_RECOVERY_SECONDS = 1


type Schedule = tuple[tuple[time, str], ...]


@dataclass(frozen=True)
class Transitions:
    enter_seconds: float = 0
    leave_seconds: float = 0
    phase_seconds: float = 0


@dataclass(frozen=True)
class Daylight:
    sensor: str | None = None
    max_age_seconds: float = 300
    hysteresis_lux: float = 0


@dataclass(frozen=True)
class Policy:
    sensors: frozenset[str]
    presence: frozenset[str]
    vacancy_timeout_seconds: float
    scene_pause_seconds: float
    daylight: float
    schedule: Schedule
    ambient: Daylight = Daylight()
    transitions: Transitions = Transitions()
    manual_seconds: float | None = None
    modes: tuple[tuple[str, str], ...] = ()
    calendar: Callable[[date], Schedule] | None = None

    def schedule_on(self, day: date) -> Schedule:
        return self.schedule if self.calendar is None else self.calendar(day)

    def scene_at(self, local: time | datetime) -> str:
        if isinstance(local, datetime):
            schedule = self.schedule_on(local.date())
            if local.time() < schedule[0][0]:
                return self.schedule_on(local.date() - timedelta(days=1))[-1][1]
            local = local.time()
        else:
            schedule = self.schedule
        return next((name for start, name in reversed(schedule) if start <= local), schedule[-1][1])


class EventKind(StrEnum):
    SENSOR_REPORT = "sensor_report"
    ZIGBEE_BRIDGE_AVAILABILITY = "zigbee_bridge_availability"
    SENSOR_AVAILABILITY = "sensor_availability"
    MANUAL_LIGHT_CHANGE = "manual_light_change"
    LIGHT_AVAILABILITY = "light_availability"
    OFF_REQUESTED = "off_requested"
    SCENE_REQUESTED = "scene_requested"
    PAUSE_AUTOMATIC_SCENES = "pause_automatic_scenes"
    RESUME_AUTOMATIC_SCENES = "resume_automatic_scenes"
    MODE = "mode"
    TICK = "tick"


@dataclass(frozen=True)
class SensorReportEvent:
    sensor: str
    active: bool | None
    lux: float | None = None
    battery: float | None = None
    lux_age_seconds: float = 0
    kind: Literal[EventKind.SENSOR_REPORT] = field(default=EventKind.SENSOR_REPORT, init=False)


@dataclass(frozen=True)
class ZigbeeBridgeAvailabilityEvent:
    online: bool
    kind: Literal[EventKind.ZIGBEE_BRIDGE_AVAILABILITY] = field(
        default=EventKind.ZIGBEE_BRIDGE_AVAILABILITY, init=False
    )


@dataclass(frozen=True)
class SensorAvailabilityEvent:
    sensor: str
    online: bool
    kind: Literal[EventKind.SENSOR_AVAILABILITY] = field(
        default=EventKind.SENSOR_AVAILABILITY, init=False
    )


@dataclass(frozen=True)
class ManualLightChangeEvent:
    """A Hue change that may report only brightness or color."""

    on: bool | None = None
    kind: Literal[EventKind.MANUAL_LIGHT_CHANGE] = field(
        default=EventKind.MANUAL_LIGHT_CHANGE, init=False
    )


@dataclass(frozen=True)
class LightAvailabilityEvent:
    light: str
    online: bool
    kind: Literal[EventKind.LIGHT_AVAILABILITY] = field(
        default=EventKind.LIGHT_AVAILABILITY, init=False
    )


@dataclass(frozen=True)
class OffRequestedEvent:
    kind: Literal[EventKind.OFF_REQUESTED] = field(default=EventKind.OFF_REQUESTED, init=False)


@dataclass(frozen=True)
class SceneRequestedEvent:
    scene: str
    kind: Literal[EventKind.SCENE_REQUESTED] = field(default=EventKind.SCENE_REQUESTED, init=False)


@dataclass(frozen=True)
class PauseAutomaticScenesEvent:
    kind: Literal[EventKind.PAUSE_AUTOMATIC_SCENES] = field(
        default=EventKind.PAUSE_AUTOMATIC_SCENES, init=False
    )


@dataclass(frozen=True)
class ResumeAutomaticScenesEvent:
    kind: Literal[EventKind.RESUME_AUTOMATIC_SCENES] = field(
        default=EventKind.RESUME_AUTOMATIC_SCENES, init=False
    )


@dataclass(frozen=True)
class ModeEvent:
    mode: str | None
    kind: Literal[EventKind.MODE] = field(default=EventKind.MODE, init=False)


@dataclass(frozen=True)
class TickEvent:
    """Check scheduled scenes and elapsed deadlines."""

    kind: Literal[EventKind.TICK] = field(default=EventKind.TICK, init=False)


type Event = (
    SensorReportEvent
    | ZigbeeBridgeAvailabilityEvent
    | SensorAvailabilityEvent
    | ManualLightChangeEvent
    | LightAvailabilityEvent
    | OffRequestedEvent
    | SceneRequestedEvent
    | PauseAutomaticScenesEvent
    | ResumeAutomaticScenesEvent
    | ModeEvent
    | TickEvent
)


@dataclass(frozen=True)
class ApplyScene:
    scene: str
    transition_seconds: float = 0


@dataclass(frozen=True)
class TurnOff:
    transition_seconds: float = 0


@dataclass(frozen=True)
class RestoreManual:
    lights: frozenset[str]
    transition_seconds: float = 0


type LightCommand = ApplyScene | TurnOff | RestoreManual


@dataclass(frozen=True)
class SceneRequest:
    """A manual choice of scene that the lights have not confirmed yet."""

    scene: str
    expires_at: float


@dataclass(frozen=True)
class AmbientReading:
    sensor: str
    lux: float
    at: float
    dark: bool


@dataclass(frozen=True)
class Recovery:
    at: float
    lights: frozenset[str]


@dataclass(frozen=True)
class Context:
    lux: float | None = None
    ambient: AmbientReading | None = None
    mode: str | None = None
    manual_until: float | None = None
    fading_until: float | None = None
    leaving: bool = False
    unreachable_lights: frozenset[str] = frozenset()
    recovery: Recovery | None = None


@dataclass(frozen=True)
class State:
    """Room snapshot with read-only sensor data."""

    context: Context = Context()
    zigbee_bridge_online: bool = False
    online_sensors: frozenset[str] = frozenset()
    readings: Mapping[str, bool] = field(default_factory=dict)
    battery: Mapping[str, float] = field(default_factory=dict)
    occupied: bool | None = None
    light_on: bool | None = None
    applied_scene: str | None = None
    schedule_scene_at_last_write: str | None = None
    vacancy_deadline: float | None = None
    scene_override: float | SceneRequest | Literal["manual", "manual_off"] | None = None
    turn_off_retry_at: float | None = None
    automatic_scene_retry_at: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "readings", MappingProxyType(dict(self.readings)))
        object.__setattr__(self, "battery", MappingProxyType(dict(self.battery)))

    def with_context(self, **changes: object) -> "State":
        return replace(self, context=replace(self.context, **changes))

    @property
    def lux(self) -> float | None:
        return self.context.lux

    @property
    def automatic_scenes_paused_until(self) -> float | None:
        return self.scene_override if isinstance(self.scene_override, (int, float)) else None

    @property
    def requested_scene(self) -> SceneRequest | None:
        return self.scene_override if isinstance(self.scene_override, SceneRequest) else None

    @property
    def manual_override(self) -> bool:
        return self.scene_override in ("manual", "manual_off") or self.requested_scene is not None


type Decision = tuple[State, LightCommand | None]


def decide(
    policy: Policy, state: State, event: Event, now: float, local: time | datetime
) -> Decision:
    """Return observations and an optional write. Commit light state only on success."""
    if state.context.fading_until is not None and now >= state.context.fading_until:
        state = state.with_context(fading_until=None)
    if state.context.manual_until is not None and now >= state.context.manual_until:
        state = _resume(state)
    if isinstance(event, ModeEvent):
        state = state.with_context(mode=event.mode)
        event = TickEvent()
    if state.context.mode is not None and state.context.mode not in dict(policy.modes):
        state = state.with_context(mode=None)
    scheduled_scene = active_scene(policy, state, local)
    paused_until = state.automatic_scenes_paused_until
    if paused_until is not None and now >= paused_until:
        state = replace(state, scene_override=None)
    if state.requested_scene is not None and now >= state.requested_scene.expires_at:
        state = replace(state, scene_override="manual")
    match event:
        case ZigbeeBridgeAvailabilityEvent() | SensorAvailabilityEvent():
            return _update_zigbee_availability(policy, state, event), None
        case LightAvailabilityEvent():
            return _light_availability(state, event, now), None
        case ManualLightChangeEvent(on=on):
            return _manual_change(policy, state, on, now), None
        case OffRequestedEvent():
            choice = _manual_change(policy, state, False, now)
            return replace(choice, light_on=state.light_on), TurnOff()
        case PauseAutomaticScenesEvent():
            if not state.manual_override:
                return replace(state, scene_override=now + policy.scene_pause_seconds), None
        case ResumeAutomaticScenesEvent():
            return _resume(state), None
        case SceneRequestedEvent(scene=requested):
            if requested and zigbee_ready(policy, state):
                return replace(
                    state.with_context(manual_until=_manual_until(policy, now), recovery=None),
                    schedule_scene_at_last_write=scheduled_scene,
                    scene_override=SceneRequest(requested, now + _SCENE_REQUEST_LIFETIME_SECONDS),
                    vacancy_deadline=_deadline_after_choice(state),
                    turn_off_retry_at=None,
                ), ApplyScene(requested)
        case SensorReportEvent():
            return _report(policy, state, event, now, scheduled_scene)
        case TickEvent() if state.zigbee_bridge_online and state.online_sensors & policy.sensors:
            return _tick(policy, state, now, scheduled_scene)
    return state, None


def active_scene(policy: Policy, state: State, local: time | datetime) -> str:
    mode = state.context.mode
    if mode is not None:
        for name, scene in policy.modes:
            if mode == name:
                return scene
    return policy.scene_at(local)


def reason(policy: Policy, state: State, now: float) -> str:
    """Explain the constraint controlling the room after this decision."""
    if not state.zigbee_bridge_online:
        return "bridge_offline"
    if state.turn_off_retry_at is not None or state.automatic_scene_retry_at is not None:
        return "light_retry"
    if state.manual_override:
        return "manual_off" if state.scene_override == "manual_off" else "manual"
    if state.context.fading_until is not None:
        return "fading_out"
    if state.scene_override is not None:
        return "paused"
    if state.occupied is None:
        return "unknown_presence"
    if not state.occupied:
        return "vacant"
    if state.context.leaving:
        return "vacancy_countdown"
    if not state.light_on and not _needs_light(policy, state, now):
        return "daylight"
    return "mode" if state.context.mode else "occupied"


def zigbee_ready(policy: Policy, state: State) -> bool:
    """The Zigbee bridge and all activity sensors are known online."""
    return state.zigbee_bridge_online and policy.sensors <= state.online_sensors


def recheck_daylight(policy: Policy, state: State) -> State:
    ambient = state.context.ambient
    if ambient is None or policy.ambient.sensor not in (None, ambient.sensor):
        return state.with_context(ambient=None, lux=None)
    return state.with_context(ambient=replace(ambient, dark=ambient.lux < policy.daylight))


def with_transition(
    command: LightCommand, policy: Policy, state: State, event: Event
) -> LightCommand:
    fades = policy.transitions
    if isinstance(command, TurnOff):
        if (
            state.context.recovery
            or state.scene_override == "manual_off"
            or isinstance(event, OffRequestedEvent)
        ):
            return TurnOff()
        return TurnOff(fades.leave_seconds)
    if isinstance(command, RestoreManual):
        return RestoreManual(command.lights, fades.enter_seconds)
    if state.context.recovery is not None or state.applied_scene is None:
        return ApplyScene(command.scene, fades.enter_seconds)
    if state.light_on and not state.requested_scene and not isinstance(event, ModeEvent):
        return ApplyScene(command.scene, fades.phase_seconds)
    return ApplyScene(command.scene, fades.enter_seconds)


def _manual_until(policy: Policy, now: float) -> float | None:
    seconds = policy.manual_seconds
    return None if seconds is None else now + seconds


def _manual_change(policy: Policy, state: State, on: bool | None, now: float) -> State:
    if on is None and state.scene_override == "manual_off":
        # Hue may send final dimming or color values after the power update.
        return state
    off = on is False
    choice = replace(
        state.with_context(
            manual_until=_manual_until(policy, now),
            fading_until=None,
            ambient=None,
            recovery=None,
        ),
        light_on=on if on is not None else state.light_on,
        applied_scene=None,
        schedule_scene_at_last_write=None,
        scene_override="manual_off" if off else "manual",
        vacancy_deadline=_deadline_after_choice(state),
        turn_off_retry_at=None,
        automatic_scene_retry_at=None,
    )
    # A timer for a light chosen in an already empty room is not a new visit.
    return _resume(choice) if off and state.occupied is False else choice


def _resume(state: State) -> State:
    return replace(
        state.with_context(manual_until=None),
        scene_override=None,
        applied_scene=None if state.manual_override else state.applied_scene,
        schedule_scene_at_last_write=None
        if state.manual_override
        else state.schedule_scene_at_last_write,
        turn_off_retry_at=None if state.scene_override == "manual_off" else state.turn_off_retry_at,
        automatic_scene_retry_at=None if state.manual_override else state.automatic_scene_retry_at,
    )


def _light_availability(state: State, event: LightAvailabilityEvent, now: float) -> State:
    missing = state.context.unreachable_lights
    recovery = state.context.recovery
    returned = recovery.lights if recovery else frozenset()
    if not event.online:
        if recovery and event.light in returned:
            remaining = returned - {event.light}
            recovery = Recovery(recovery.at, remaining) if remaining else None
        return state.with_context(unreachable_lights=missing | {event.light}, recovery=recovery)
    if event.light not in missing:
        return state
    # Several bulbs may reboot together. Let Hue finish publishing their startup values.
    return replace(
        state.with_context(
            unreachable_lights=missing - {event.light},
            recovery=Recovery(now + LIGHT_RECOVERY_SECONDS, returned | {event.light}),
        ),
        automatic_scene_retry_at=None,
        turn_off_retry_at=None,
    )


def _update_zigbee_availability(
    policy: Policy, state: State, event: ZigbeeBridgeAvailabilityEvent | SensorAvailabilityEvent
) -> State:
    match event:
        case ZigbeeBridgeAvailabilityEvent(online=True):
            return replace(state, zigbee_bridge_online=True)
        case ZigbeeBridgeAvailabilityEvent(online=False):
            state = replace(state, zigbee_bridge_online=False, online_sensors=frozenset())
        case SensorAvailabilityEvent(sensor=sensor, online=True):
            return replace(state, online_sensors=state.online_sensors | {sensor})
        case SensorAvailabilityEvent(sensor=sensor, online=False):
            state = replace(state, online_sensors=state.online_sensors - {sensor})
            if sensor not in policy.sensors:
                return state.with_context(ambient=None, lux=None)
            present = policy.presence & state.online_sensors
            if any(state.readings.get(key) for key in present):
                # Losing another detector cannot invalidate a seated person's
                # last positive report. Forget negative evidence for shutdown.
                active = {key: True for key in present if state.readings.get(key)}
                return replace(state, readings=active, vacancy_deadline=None)
    return _forget_occupancy(state)


def _forget_occupancy(state: State) -> State:
    return replace(
        state,
        context=replace(state.context, ambient=None, leaving=False, lux=None),
        readings={},
        vacancy_deadline=None,
        # A sensor outage invalidates automatic vacancy decisions, but a user request still stands.
        turn_off_retry_at=state.turn_off_retry_at if state.scene_override == "manual_off" else None,
        occupied=None,
    )


def _report(
    policy: Policy, state: State, report: SensorReportEvent, now: float, scene: str
) -> Decision:
    if report.sensor not in state.online_sensors or not state.zigbee_bridge_online:
        return state, None
    if report.lux is not None and policy.ambient.sensor in (None, report.sensor):
        state = _observe_lux(policy, state, report, now)
    if report.battery is not None:
        state = replace(state, battery={**state.battery, report.sensor: report.battery})
    if report.active is None or report.sensor not in policy.sensors:
        return state, None
    readings = {**state.readings, report.sensor: report.active}
    state = replace(state, readings=readings)
    presence_detected = any(readings.get(sensor) for sensor in policy.presence)
    all_presence_sensors_reported = policy.presence <= readings.keys()
    if report.active or presence_detected:
        vacancy_deadline = None
        if all_presence_sensors_reported and not presence_detected and _can_clear(policy, state):
            vacancy_deadline = now + policy.vacancy_timeout_seconds
        state = replace(
            state.with_context(leaving=False),
            occupied=True,
            vacancy_deadline=vacancy_deadline,
            turn_off_retry_at=state.turn_off_retry_at
            if state.scene_override == "manual_off"
            else None,
        )
        if state.light_on or _automatic_scenes_paused(state) or state.context.recovery:
            return state, None
        if state.applied_scene == scene and state.schedule_scene_at_last_write == scene:
            return state, None
        if not _needs_light(policy, state, now):
            return state, None
        return replace(state, schedule_scene_at_last_write=scene), ApplyScene(scene)
    if (
        all_presence_sensors_reported
        and _can_clear(policy, state)
        and state.vacancy_deadline is None
        and state.occupied is not False
    ):
        state = replace(
            state.with_context(leaving=bool(policy.presence)),
            vacancy_deadline=now + _vacancy_delay_seconds(policy, state),
        )
    elif state.occupied and all_presence_sensors_reported and report.sensor in policy.presence:
        state = state.with_context(leaving=True)
    return state, None


def _observe_lux(policy: Policy, state: State, report: SensorReportEvent, now: float) -> State:
    lux = report.lux
    assert lux is not None
    state = state.with_context(lux=lux)
    # The room's own lamps contaminate the reading until the fade finishes.
    if state.light_on or state.context.fading_until is not None:
        return state
    at = now - report.lux_age_seconds
    previous = state.context.ambient
    threshold = policy.daylight
    if previous is not None and at < previous.at:
        return state
    if (
        previous is not None
        and previous.sensor == report.sensor
        and previous.dark
        and at - previous.at <= policy.ambient.max_age_seconds
    ):
        threshold += policy.ambient.hysteresis_lux
    return state.with_context(ambient=AmbientReading(report.sensor, lux, at, lux < threshold))


def _needs_light(policy: Policy, state: State, now: float) -> bool:
    if state.context.mode is not None:
        return True
    sample = state.context.ambient
    return sample is None or now - sample.at > policy.ambient.max_age_seconds or sample.dark


def _can_clear(policy: Policy, state: State) -> bool:
    # An offline radar may be the only one covering a seated person.
    return policy.presence <= state.online_sensors and bool(policy.sensors & state.online_sensors)


def _tick(policy: Policy, state: State, now: float, scene: str) -> Decision:
    if state.vacancy_deadline is not None and now >= state.vacancy_deadline:
        state = replace(state, occupied=False, vacancy_deadline=None)
        return _turn_off_vacant_room(state)
    if state.turn_off_retry_at is not None and now >= state.turn_off_retry_at:
        if state.scene_override == "manual_off":
            return replace(state, turn_off_retry_at=None), TurnOff()
        return _turn_off_vacant_room(state)
    state = _start_missing_countdown(policy, state, now)
    if state.automatic_scene_retry_at is not None and now < state.automatic_scene_retry_at:
        return state, None
    if state.requested_scene is not None:
        return replace(state, schedule_scene_at_last_write=scene), ApplyScene(
            state.requested_scene.scene
        )
    if state.context.recovery is not None:
        return _reconcile(policy, state, now, scene, state.context.recovery)
    if not state.occupied or state.context.leaving or _automatic_scenes_paused(state):
        return state, None
    if state.schedule_scene_at_last_write == scene and state.applied_scene is not None:
        return state, None
    if state.light_on or _needs_light(policy, state, now):
        return replace(state, schedule_scene_at_last_write=scene), ApplyScene(scene)
    return state, None


def _reconcile(
    policy: Policy, state: State, now: float, scene: str, recovery: Recovery
) -> Decision:
    if now < recovery.at:
        return state, None
    if state.scene_override == "manual_off":
        return state, TurnOff()
    if state.manual_override:
        if state.applied_scene is not None:
            # Keep the choice through a failed write, which clears the confirmed scene.
            request = SceneRequest(state.applied_scene, now + _SCENE_REQUEST_LIFETIME_SECONDS)
            return replace(state, scene_override=request), ApplyScene(request.scene)
        return state, RestoreManual(recovery.lights)
    if _automatic_scenes_paused(state):
        return state.with_context(recovery=None), None
    if state.occupied is None or state.context.leaving:
        return state, None
    if state.occupied and (state.light_on or _needs_light(policy, state, now)):
        return replace(state, schedule_scene_at_last_write=scene), ApplyScene(scene)
    return state, TurnOff()


def _start_missing_countdown(policy: Policy, state: State, now: float) -> State:
    """Cover a light that no sensor report will switch off.

    It may have come on in a vacant room, or stayed on through an outage. Presence sensors
    must all report vacancy first.
    """
    if state.occupied or state.light_on is None:
        return state
    if state.vacancy_deadline is not None or state.turn_off_retry_at is not None:
        return state
    if not _can_clear(policy, state) or (not state.light_on and not state.manual_override):
        return state
    if any(state.readings.get(sensor) is not False for sensor in policy.presence):
        return state
    return replace(state, vacancy_deadline=now + _vacancy_delay_seconds(policy, state))


def _vacancy_delay_seconds(policy: Policy, state: State) -> float:
    """A light chosen for a room without a visit lasts at least as long as a pause."""
    if (
        state.occupied
        or state.scene_override == "manual_off"
        or not _automatic_scenes_paused(state)
    ):
        return policy.vacancy_timeout_seconds
    return max(policy.vacancy_timeout_seconds, policy.scene_pause_seconds)


def _deadline_after_choice(state: State) -> float | None:
    """A new choice in a room that is not occupied starts its countdown over."""
    return state.vacancy_deadline if state.occupied else None


def _turn_off_vacant_room(state: State) -> Decision:
    # A first negative report on startup says nothing about who chose the light.
    write = (
        state.light_on is True
        or state.turn_off_retry_at is not None
        or state.context.recovery is not None
    )
    state = replace(
        state.with_context(manual_until=None, leaving=False),
        scene_override=None,
        turn_off_retry_at=None,
        automatic_scene_retry_at=None,
    )
    return state, TurnOff() if write else None


def _automatic_scenes_paused(state: State) -> bool:
    return state.scene_override is not None
