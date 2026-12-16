"""Synchronous room policy. Elapsed time is monotonic seconds."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Literal

from circadia.controls import DaylightControl, Inputs, Levels, Signal
from circadia.lighting import Dim, RoomRules, Undim, Waking, ZoneChoice, ZoneState

_SCENE_REQUEST_LIFETIME_SECONDS = 60
LIGHT_RECOVERY_SECONDS = 1
# Scenes with a fixed meaning: all lamps off, and leave every lamp to the people in the room.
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


@dataclass(frozen=True)
class Transitions:
    enter_seconds: float = 0
    leave_seconds: float = 0
    phase_seconds: float = 0
    warn_seconds: float = 0
    # Already so dark that these scenes only fade out.
    unwarned_scenes: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ScheduledChange:
    at: datetime
    scene: str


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
    daylight: float | None
    schedule: Schedule
    ambient: Daylight = Daylight()
    transitions: Transitions = Transitions()
    manual_seconds: float | None = None
    modes: tuple[tuple[str, str], ...] = ()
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
    CONTEXT = "context"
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
    """Room power after the change, plus its source when Hue identifies a lamp."""

    on: bool | None = None
    light: str | None = None
    properties: frozenset[str] = frozenset()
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
class ContextEvent(Signal):
    kind: Literal[EventKind.CONTEXT] = field(default=EventKind.CONTEXT, init=False)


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
    | ContextEvent
    | TickEvent
)

# What a person can ask of a room, through Circadia's MQTT interface.
type RoomRequest = (
    OffRequestedEvent
    | SceneRequestedEvent
    | PauseAutomaticScenesEvent
    | ResumeAutomaticScenesEvent
    | ModeEvent
)


# Somebody who does one of these is still interested in the light.
_CHOICES = (
    ManualLightChangeEvent,
    OffRequestedEvent,
    SceneRequestedEvent,
    PauseAutomaticScenesEvent,
    ResumeAutomaticScenesEvent,
    ModeEvent,
)


@dataclass(frozen=True)
class ApplyScene:
    scene: str
    transition_seconds: float = 0
    protected: frozenset[str] = frozenset()
    restore: frozenset[str] = frozenset()
    zones: tuple[ZoneChoice, ...] = ()
    only: frozenset[str] = frozenset()
    levels: Levels | None = None


@dataclass(frozen=True)
class TurnOff:
    transition_seconds: float = 0


@dataclass(frozen=True)
class RestoreManual:
    lights: frozenset[str]
    transition_seconds: float = 0


type LightCommand = ApplyScene | TurnOff | RestoreManual | Dim | Undim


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
class LampHold:
    light: str
    properties: frozenset[str]
    until: float | None


@dataclass(frozen=True)
# One flat snapshot per room, so that a change never reaches into nested state.
class Context:  # pylint: disable=too-many-instance-attributes
    lux: float | None = None
    ambient: AmbientReading | None = None
    mode: str | None = None
    inputs: Inputs = Inputs()
    control: DaylightControl = DaylightControl()
    manual_until: float | None = None
    fading_until: float | None = None
    leaving: bool = False
    # The lamps are dimmed until the vacancy deadline.
    warning: bool = False
    unreachable_lights: frozenset[str] = frozenset()
    recovery: Recovery | None = None
    holds: tuple[LampHold, ...] = ()
    zones: ZoneState = ZoneState()
    hands_off: bool = False
    waking: Waking = Waking()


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
    holds = state.context.holds
    if holds:
        active = tuple(h for h in holds if h.until is None or now < h.until)
        if active != holds:
            state = replace(state.with_context(holds=active), schedule_scene_at_last_write=None)
    if policy.rules.sources or state.context.inputs.leases or isinstance(event, ModeEvent):
        previous_mode = state.context.mode
        state = _select_mode(policy, state, event, now)
        if previous_mode != state.context.mode and policy.rules.adaptive:
            state = replace(state, schedule_scene_at_last_write=None)
    warned = state.context.warning
    if warned:
        state = _continue_warning(policy, state, event, now)
    if isinstance(event, (ModeEvent, ContextEvent)):
        event = TickEvent()
    state, command = _room_decision(policy, state, event, now, local)
    if state.context.warning:
        # Wait with every other change until somebody is back.
        return state, command
    if warned and command is None and state.light_on is not False:
        command = Undim()
    if policy.rules.zones or state.context.zones != ZoneState():
        state = _observe_zones(policy, state, event, now)
        if isinstance(event, (SensorReportEvent, TickEvent)):
            command = _zone_command(policy, state, command, now, local)
    if policy.rules.adaptive and isinstance(event, (SensorReportEvent, TickEvent)):
        command = _adapt(policy, state, command, now, local)
    state, command = _wake_up(policy, state, command, now, local)
    if isinstance(command, ApplyScene) and state.context.holds:
        protected = frozenset(h.light for h in state.context.holds)
        recovery = state.context.recovery
        restore = protected & recovery.lights if recovery else frozenset()
        if warned:
            restore = protected
        command = replace(command, protected=protected, restore=restore)
    return state, command


def _continue_warning(policy: Policy, state: State, event: Event, now: float) -> State:
    """Keep the warning unless somebody uses the lights or the countdown was dropped."""
    if isinstance(event, _CHOICES):
        deadline = now + policy.vacancy_timeout_seconds
        return replace(state.with_context(warning=False), vacancy_deadline=deadline)
    return state.with_context(warning=state.vacancy_deadline is not None)


def _select_mode(policy: Policy, state: State, event: Event, now: float) -> State:
    if isinstance(event, ModeEvent):
        return state.with_context(mode=event.mode, inputs=Inputs())
    inputs = state.context.inputs
    if state.context.mode and not inputs.winner:
        # An explicit mode remains in control until cleared.
        return state
    signal = event if isinstance(event, ContextEvent) else None
    if not signal and not inputs.leases:
        return state
    inputs = inputs.update(policy.rules.sources, signal, now)
    winner = inputs.winner
    return state.with_context(mode=winner.mode if winner else None, inputs=inputs)


def _adapt(
    policy: Policy, state: State, command: LightCommand | None, now: float, local: time | datetime
) -> LightCommand | None:
    plan = policy.rules.adaptive
    if not plan or state.context.mode or _automatic_scenes_paused(state):
        return command
    if not state.occupied or state.context.leaving:
        return command
    scene = active_scene(policy, state, local)
    if scene in plan.exempt_scenes:
        return command
    control = state.context.control
    phase = policy.rules.phase_at(local) if policy.rules.phase_at else None
    levels = control.levels(plan, phase, now, policy.ambient.max_age_seconds)
    if isinstance(command, ApplyScene):
        # A partial zone update cannot commit new levels for the whole room.
        return replace(command, levels=control.applied if command.only else levels)
    if command or levels == control.applied or not _settled(state, scene):
        return command
    # Keep zone recipes intact and avoid restarting their fades.
    zones = state.context.zones.applied
    eligible = frozenset(policy.lights).difference(item.light for item in zones)
    if eligible.issubset(hold.light for hold in state.context.holds):
        return None
    return ApplyScene(scene, zones=zones, only=eligible, levels=levels)


def _wake_up(
    policy: Policy, state: State, command: LightCommand | None, now: float, local: time | datetime
) -> Decision:
    """Begin the first visit of the phase with the night's light and let the bridge brighten it."""
    plan, phase_at = policy.rules.wake_up, policy.rules.phase_at
    if plan is None or phase_at is None:
        return state, command
    scene = policy.scene_at(local)
    waking = state.context.waking.observe(plan, phase_at(local), scene, bool(state.occupied), now)
    state = state.with_context(waking=waking)
    levels = waking.levels(plan, scene, now)
    if levels is None or _left_alone(state) or state.context.mode or state.context.holds:
        return state, command
    if isinstance(command, ApplyScene) and command.scene == scene and not command.only:
        return state.with_context(waking=replace(waking, fading=False)), replace(
            command, levels=levels
        )
    zones = state.context.zones.applied
    lights = frozenset(policy.lights).difference(item.light for item in zones)
    if command is not None or waking.fading or not lights or not _settled(state, scene):
        return state, command
    fade = ApplyScene(scene, waking.remaining_seconds(plan, now), zones=zones, only=lights)
    return state.with_context(waking=replace(waking, fading=True)), fade


def _observe_zones(policy: Policy, state: State, event: Event, now: float) -> State:
    if state.occupied is None:
        return state.with_context(zones=ZoneState(applied=state.context.zones.applied))
    if not state.occupied:
        return state.with_context(zones=ZoneState())
    motion = None
    if (
        isinstance(event, SensorReportEvent)
        and event.active
        and event.sensor in state.online_sensors
        and event.sensor not in policy.presence
    ):
        motion = (event.sensor, now + policy.vacancy_timeout_seconds)
    zones = state.context.zones.observe(
        policy.rules.zones,
        state.readings,
        policy.presence,
        now,
        motion=motion,
    )
    return state.with_context(zones=zones)


def _zone_command(
    policy: Policy, state: State, command: LightCommand | None, now: float, local: time | datetime
) -> LightCommand | None:
    if not state.occupied or state.context.leaving or _left_alone(state):
        return command
    zones = state.context.zones
    choices = () if state.context.mode else zones.select(policy.rules, now, local)
    if isinstance(command, ApplyScene):
        return replace(command, zones=choices)
    if (
        command is not None
        or state.applied_scene is None
        or state.context.recovery
        or state.automatic_scene_retry_at is not None
        or state.applied_scene != active_scene(policy, state, local)
    ):
        return command
    changed = zones.changed_lights(choices)
    if changed.issubset(hold.light for hold in state.context.holds):
        return None
    return ApplyScene(state.applied_scene, zones=choices, only=changed)


def _room_decision(
    policy: Policy, state: State, event: Event, now: float, local: time | datetime
) -> Decision:
    if state.context.fading_until is not None and now >= state.context.fading_until:
        state = state.with_context(fading_until=None)
    if state.context.manual_until is not None and now >= state.context.manual_until:
        state = _resume(state)
    if state.context.mode is not None and state.context.mode not in dict(policy.modes):
        state = state.with_context(mode=None)
    scheduled_scene = active_scene(policy, state, local)
    if state.context.hands_off != (scheduled_scene == HANDS_OFF):
        state = state.with_context(hands_off=not state.context.hands_off)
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
        case ManualLightChangeEvent():
            return _adjust_light(policy, state, event, now, scheduled_scene), None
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
                    state.with_context(
                        manual_until=_manual_until(policy, now), recovery=None, holds=()
                    ),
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
    if state.context.warning:
        return "warning"
    if state.manual_override:
        return "manual_off" if state.scene_override == "manual_off" else "manual"
    if state.context.fading_until is not None:
        return "fading_out"
    if state.scene_override is not None:
        return "paused"
    return _automatic_reason(policy, state, now)


def zigbee_ready(policy: Policy, state: State) -> bool:
    """The Zigbee bridge and all activity sensors are known online."""
    return state.zigbee_bridge_online and policy.sensors <= state.online_sensors


def recheck_daylight(policy: Policy, state: State) -> State:
    ambient = state.context.ambient
    if ambient is None or policy.ambient.sensor not in (None, ambient.sensor):
        return state.with_context(ambient=None, lux=None)
    dark = policy.daylight is None or ambient.lux < policy.daylight
    return state.with_context(ambient=replace(ambient, dark=dark))


def rebind(policy: Policy, state: State) -> State:
    """Forget what came from lamps and sensors that no longer belong to the room."""
    context = state.context
    sensors = policy.sensors | {policy.ambient.sensor}
    readings = {key: value for key, value in state.readings.items() if key in policy.sensors}
    recovery = context.recovery
    if recovery is not None:
        lights = recovery.lights.intersection(policy.lights)
        recovery = replace(recovery, lights=lights) if lights else None
    state = replace(
        state.with_context(
            holds=tuple(hold for hold in context.holds if hold.light in policy.lights),
            unreachable_lights=context.unreachable_lights.intersection(policy.lights),
            recovery=recovery,
            zones=ZoneState(),
        ),
        online_sensors=frozenset(key for key in state.online_sensors if key in sensors),
        battery={key: value for key, value in state.battery.items() if key in sensors},
        # The lamps may be new, so write the scene of an occupied room again.
        schedule_scene_at_last_write=None,
    )
    if context.ambient is not None and context.ambient.sensor not in sensors:
        state = state.with_context(ambient=None, lux=None)
    if not any(readings.get(sensor) for sensor in policy.presence):
        # Another room may now have the sensor that saw somebody. A light that is on gets a
        # new countdown.
        state = _forget_occupancy(state)
    return replace(state, readings=readings)


def with_transition(
    command: LightCommand, policy: Policy, state: State, event: Event
) -> LightCommand:
    fades = policy.transitions
    if isinstance(command, Dim | Undim):
        return command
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
    if command.transition_seconds:
        # The room chose this fade itself, such as the rest of a wake-up ramp.
        return command
    if (
        command.only
        and command.levels
        and command.levels != state.context.control.applied
        and policy.rules.adaptive
    ):
        return replace(command, transition_seconds=min(5, policy.rules.adaptive.interval_seconds))
    if state.context.recovery is not None or state.applied_scene is None or command.only:
        return replace(command, transition_seconds=fades.enter_seconds)
    if (
        state.light_on
        and not state.requested_scene
        and not isinstance(event, (ModeEvent, ContextEvent))
    ):
        seconds = max(5, fades.phase_seconds) if command.levels else fades.phase_seconds
        return replace(command, transition_seconds=seconds)
    return replace(command, transition_seconds=fades.enter_seconds)


def _automatic_reason(policy: Policy, state: State, now: float) -> str:
    if state.context.hands_off:
        return "hands_off"
    if not state.occupied:
        return "unknown_presence" if state.occupied is None else "vacant"
    if state.context.leaving:
        return "vacancy_countdown"
    if state.context.holds:
        return "manual_lights"
    if not state.light_on and not _needs_light(policy, state, now):
        return "daylight"
    return "mode" if state.context.mode else "occupied"


def _manual_until(policy: Policy, now: float) -> float | None:
    seconds = policy.manual_seconds
    return None if seconds is None else now + seconds


def _adjust_light(
    policy: Policy, state: State, event: ManualLightChangeEvent, now: float, scene: str
) -> State:
    # A confirmed whole-room off, a one-lamp room and unscoped reports retain
    # room semantics. Editing a deliberate room choice does not release it.
    light = event.light
    if event.on is False or light is None or len(policy.lights) < 2 or state.manual_override:
        return _manual_change(policy, state, event.on, now)
    if light not in policy.lights:
        return state
    holds = {hold.light: hold for hold in state.context.holds}
    properties = event.properties
    if light in holds:
        properties |= holds[light].properties
    holds[light] = LampHold(light, properties, _manual_until(policy, now))
    # One lamp switched on in daylight should not turn its neighbours on too.
    last = state.schedule_scene_at_last_write
    if state.occupied and state.light_on is not True and state.applied_scene is None:
        last = scene
    return replace(
        state.with_context(holds=tuple(holds.values()), fading_until=None),
        light_on=event.on if event.on is not None else state.light_on,
        schedule_scene_at_last_write=last,
        vacancy_deadline=_deadline_after_choice(state),
        turn_off_retry_at=None,
    )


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
            holds=(),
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
    manual = state.manual_override or bool(state.context.holds)
    return replace(
        state.with_context(manual_until=None, holds=()),
        scene_override=None,
        applied_scene=None if manual else state.applied_scene,
        schedule_scene_at_last_write=None if manual else state.schedule_scene_at_last_write,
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
    if not event.online and (
        isinstance(event, ZigbeeBridgeAvailabilityEvent) or event.sensor == policy.ambient.sensor
    ):
        state = state.with_context(control=replace(state.context.control, at=None))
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
            state.with_context(leaving=False, warning=False),
            occupied=True,
            vacancy_deadline=vacancy_deadline,
            turn_off_retry_at=state.turn_off_retry_at
            if state.scene_override == "manual_off"
            else None,
        )
        if state.light_on or _left_alone(state) or state.context.recovery:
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
    at = now - report.lux_age_seconds
    if policy.rules.adaptive and report.lux_age_seconds <= policy.ambient.max_age_seconds:
        control = state.context.control.observe(
            policy.rules.adaptive, lux, at, policy.ambient.max_age_seconds
        )
        state = state.with_context(control=control)
    # The room's own lamps contaminate the reading until the fade finishes.
    if state.light_on or state.context.fading_until is not None:
        return state
    previous = state.context.ambient
    # A room that ignores daylight counts as dark at any light level.
    threshold = float("inf") if policy.daylight is None else policy.daylight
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
    if state.context.mode is not None or policy.daylight is None:
        return True
    sample = state.context.ambient
    return sample is None or now - sample.at > policy.ambient.max_age_seconds or sample.dark


def _can_clear(policy: Policy, state: State) -> bool:
    # An offline radar may be the only one covering a seated person.
    return policy.presence <= state.online_sensors and bool(policy.sensors & state.online_sensors)


def _tick(policy: Policy, state: State, now: float, scene: str) -> Decision:
    if state.vacancy_deadline is not None and now >= state.vacancy_deadline:
        return _end_countdown(policy, state, now)
    if state.turn_off_retry_at is not None and now >= state.turn_off_retry_at:
        if state.scene_override == "manual_off":
            return replace(state, turn_off_retry_at=None), TurnOff()
        return _turn_off_vacant_room(state)
    state = _start_missing_countdown(policy, state, now)
    retry_at = state.automatic_scene_retry_at
    if state.context.warning or (retry_at is not None and now < retry_at):
        return state, None
    if state.requested_scene is not None:
        return replace(state, schedule_scene_at_last_write=scene), ApplyScene(
            state.requested_scene.scene
        )
    if state.context.recovery is not None:
        return _reconcile(policy, state, now, scene, state.context.recovery)
    if not state.occupied or state.context.leaving or _left_alone(state):
        return state, None
    if state.schedule_scene_at_last_write == scene and (
        state.applied_scene is not None or state.context.holds
    ):
        return state, None
    if state.light_on or _needs_light(policy, state, now):
        return replace(state, schedule_scene_at_last_write=scene), ApplyScene(scene)
    return state, None


def _end_countdown(policy: Policy, state: State, now: float) -> Decision:
    if _should_warn(policy, state):
        seconds = policy.transitions.warn_seconds
        state = replace(state.with_context(warning=True), vacancy_deadline=now + seconds)
        return state, Dim(transition_seconds=min(Dim.transition_seconds, seconds))
    return _turn_off_vacant_room(replace(state, occupied=False, vacancy_deadline=None))


def _should_warn(policy: Policy, state: State) -> bool:
    context = state.context
    if not policy.transitions.warn_seconds or context.warning:
        return False
    if state.light_on is not True or context.hands_off or context.recovery is not None:
        return False
    if state.applied_scene is None or context.holds or context.control.applied:
        return True
    scenes = {state.applied_scene, *(choice.scene for choice in context.zones.applied)}
    return not scenes <= policy.transitions.unwarned_scenes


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
    if state.context.hands_off:
        return state, RestoreManual(recovery.lights)
    if state.occupied is None or state.context.leaving:
        return state, None
    if state.occupied and recovery.lights.issubset(h.light for h in state.context.holds):
        return state, RestoreManual(recovery.lights)
    if state.occupied and (state.light_on or _needs_light(policy, state, now)):
        return replace(state, schedule_scene_at_last_write=scene), ApplyScene(scene)
    return state, TurnOff()


def _start_missing_countdown(policy: Policy, state: State, now: float) -> State:
    """Cover a light that no sensor report will switch off.

    It may have come on in a vacant room, or stayed on through an outage. Presence sensors
    must all report vacancy first.
    """
    if state.occupied or state.light_on is None or state.context.hands_off:
        return state
    if state.vacancy_deadline is not None or state.turn_off_retry_at is not None:
        return state
    if not _can_clear(policy, state) or (
        not state.light_on and not state.manual_override and not state.context.holds
    ):
        return state
    if any(state.readings.get(sensor) is not False for sensor in policy.presence):
        return state
    return replace(state, vacancy_deadline=now + _vacancy_delay_seconds(policy, state))


def _vacancy_delay_seconds(policy: Policy, state: State) -> float:
    """A light chosen for a room without a visit lasts at least as long as a pause."""
    if (
        state.occupied
        or state.scene_override == "manual_off"
        or not (_automatic_scenes_paused(state) or state.context.holds)
    ):
        return policy.vacancy_timeout_seconds
    return max(policy.vacancy_timeout_seconds, policy.scene_pause_seconds)


def _deadline_after_choice(state: State) -> float | None:
    """A new choice in a room that is not occupied starts its countdown over."""
    return state.vacancy_deadline if state.occupied else None


def _turn_off_vacant_room(state: State) -> Decision:
    # A first negative report on startup says nothing about who chose the light.
    write = not state.context.hands_off and (
        state.light_on is True
        or state.turn_off_retry_at is not None
        or state.context.recovery is not None
    )
    if state.context.inputs.leases:
        state = state.with_context(inputs=Inputs(), mode=None)
    state = replace(
        state.with_context(manual_until=None, leaving=False, warning=False, holds=()),
        scene_override=None,
        turn_off_retry_at=None,
        automatic_scene_retry_at=None,
    )
    return state, TurnOff() if write else None


def _automatic_scenes_paused(state: State) -> bool:
    return state.scene_override is not None


def _left_alone(state: State) -> bool:
    return state.context.hands_off or _automatic_scenes_paused(state)


def _settled(state: State, scene: str) -> bool:
    """The lit lamps show the scene, and no visit end, outage or retry is pending."""
    return (
        state.light_on is True
        and state.applied_scene == scene
        and not state.context.leaving
        and state.context.recovery is None
        and state.automatic_scene_retry_at is None
    )
