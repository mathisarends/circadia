from dataclasses import replace
from datetime import datetime, time

from circadia.domain.availability import (
    update_light_availability,
    update_zigbee_availability,
    zigbee_ready,
)
from circadia.domain.commands import ApplyScene, TurnOff, Undim
from circadia.domain.controls import Inputs
from circadia.domain.events import (
    AiringEvent,
    AirReportEvent,
    ContextEvent,
    Event,
    LightAvailabilityEvent,
    ManualLightChangeEvent,
    ModeEvent,
    OffRequestedEvent,
    PauseAutomaticScenesEvent,
    ResumeAutomaticScenesEvent,
    SceneRequestedEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.domain.lighting import ZoneState
from circadia.domain.manual import adjust_light, manual_change, request_scene, resume
from circadia.domain.policy import HANDS_OFF, Policy
from circadia.domain.scenes import SceneContext, active_scene, observe_zones
from circadia.domain.sensors import needs_light, sensor_report
from circadia.domain.signals import EntrySignal, observe_air, stop_signal
from circadia.domain.state import Decision, State
from circadia.domain.timers import tick

_CANCEL_WARNING_EVENTS = (
    ManualLightChangeEvent,
    OffRequestedEvent,
    SceneRequestedEvent,
    PauseAutomaticScenesEvent,
    ResumeAutomaticScenesEvent,
    ModeEvent,
)


def decide(
    policy: Policy, state: State, event: Event, now: float, local: time | datetime
) -> Decision:
    plan = policy.climate
    if plan:
        state = observe_air(plan, state, event, now)
        if isinstance(event, SensorAvailabilityEvent) and event.sensor == plan.sensor:
            return state, None
    if isinstance(event, (AirReportEvent, AiringEvent)):
        return state, None
    result = _lighting(policy, state, event, now, local)
    if plan is None:
        pulse = state.climate.pulse
        return stop_signal(result, pulse) if pulse else result
    signal = EntrySignal(policy, plan, now, local)
    return signal.apply(state, event, result)


def _lighting(
    policy: Policy, state: State, event: Event, now: float, local: time | datetime
) -> Decision:
    state = _follow_mode(policy, _expire_holds(state, now), event, now)
    warned = state.context.warning
    if warned:
        state = _continue_warning(policy, state, event, now)
    if isinstance(event, (ModeEvent, ContextEvent)):
        event = TickEvent()
    state, command = _room_decision(policy, state, event, now, local)
    if state.context.warning:
        return state, command
    if warned and command is None and state.light_on is not False:
        command = Undim()
    has_zones = bool(policy.rules.zones) or state.context.zones != ZoneState()
    if has_zones:
        state = observe_zones(policy, state, event, now)
    scenes = SceneContext(policy, state, now, local)
    if isinstance(event, (SensorReportEvent, TickEvent)):
        if has_zones:
            command = scenes.zone_command(command)
        command = scenes.adapt_to_daylight(command)
    state, command = scenes.wake_up(command)
    if isinstance(command, ApplyScene) and state.context.holds:
        command = _protect_lamps(state, command, warned=warned)
    return state, command


def reason(policy: Policy, state: State, now: float) -> str:
    fault = _fault(state)
    if fault is not None:
        return fault
    if state.context.warning:
        return "warning"
    if state.manual_override:
        return "manual_off" if state.scene_override == "manual_off" else "manual"
    if state.context.fading_until is not None:
        return "fading_out"
    if state.scene_override is not None:
        return "paused"
    return _automatic_reason(policy, state, now)


def _fault(state: State) -> str | None:
    if not state.zigbee_bridge_online:
        return "bridge_offline"
    if (
        state.turn_off_retry_at is not None
        or state.automatic_scene_retry_at is not None
    ):
        return "light_retry"
    return None


def _follow_mode(policy: Policy, state: State, event: Event, now: float) -> State:
    if (
        not policy.rules.sources
        and not state.context.inputs.leases
        and not isinstance(event, ModeEvent)
    ):
        return state
    selected = _select_mode(policy, state, event, now)
    if selected.context.mode != state.context.mode and policy.rules.adaptive:
        return replace(selected, schedule_scene_at_last_write=None)
    return selected


def _expire_holds(state: State, now: float) -> State:
    holds = state.context.holds
    active = tuple(hold for hold in holds if hold.until is None or now < hold.until)
    if active == holds:
        return state
    return replace(state.with_context(holds=active), schedule_scene_at_last_write=None)


def _protect_lamps(state: State, command: ApplyScene, *, warned: bool) -> ApplyScene:
    protected = frozenset(hold.light for hold in state.context.holds)
    recovery = state.context.recovery
    if warned:
        restore = protected
    elif recovery:
        restore = protected & recovery.lights
    else:
        restore = frozenset()
    return replace(command, protected=protected, restore=restore)


def _room_decision(
    policy: Policy, state: State, event: Event, now: float, local: time | datetime
) -> Decision:
    state = _drop_outdated(policy, state, now)
    scene = active_scene(policy, state, local)
    state = state.with_context(hands_off=scene == HANDS_OFF)
    command = None
    match event:
        case ZigbeeBridgeAvailabilityEvent() | SensorAvailabilityEvent():
            state = update_zigbee_availability(policy, state, event)
        case LightAvailabilityEvent():
            state = update_light_availability(state, event, now)
        case ManualLightChangeEvent():
            state = adjust_light(policy, state, event, now, scene)
        case OffRequestedEvent():
            choice = manual_change(policy, state, now, on=False)
            state, command = replace(choice, light_on=state.light_on), TurnOff()
        case PauseAutomaticScenesEvent() if not state.manual_override:
            state = replace(state, scene_override=now + policy.scene_pause_seconds)
        case ResumeAutomaticScenesEvent():
            state = resume(state)
        case SceneRequestedEvent() if event.scene and zigbee_ready(policy, state):
            return request_scene(policy, state, event.scene, now, scene)
        case SensorReportEvent():
            return sensor_report(policy, state, event, now, scene)
        case TickEvent() if (
            state.zigbee_bridge_online and state.online_sensors & policy.sensors
        ):
            return tick(policy, state, now, scene)
    return state, command


def _drop_outdated(policy: Policy, state: State, now: float) -> State:
    if state.context.fading_until is not None and now >= state.context.fading_until:
        state = state.with_context(fading_until=None)
    if state.context.manual_until is not None and now >= state.context.manual_until:
        state = resume(state)
    if state.context.mode is not None and state.context.mode not in dict(policy.modes):
        state = state.with_context(mode=None)
    paused_until = state.automatic_scenes_paused_until
    if paused_until is not None and now >= paused_until:
        state = replace(state, scene_override=None)
    if state.requested_scene is not None and now >= state.requested_scene.expires_at:
        state = replace(state, scene_override="manual")
    return state


def _continue_warning(policy: Policy, state: State, event: Event, now: float) -> State:
    if isinstance(event, _CANCEL_WARNING_EVENTS):
        deadline = now + policy.vacancy_timeout_seconds
        return replace(state.with_context(warning=False), vacancy_deadline=deadline)
    return state.with_context(warning=state.vacancy_deadline is not None)


def _select_mode(policy: Policy, state: State, event: Event, now: float) -> State:
    if isinstance(event, ModeEvent):
        return state.with_context(mode=event.mode, inputs=Inputs())
    inputs = state.context.inputs
    explicit_mode = state.context.mode and not inputs.winner
    if explicit_mode:
        return state
    signal = event if isinstance(event, ContextEvent) else None
    if not signal and not inputs.leases:
        return state
    inputs = inputs.update(policy.rules.sources, signal, now)
    winner = inputs.winner
    return state.with_context(mode=winner.mode if winner else None, inputs=inputs)


def _automatic_reason(policy: Policy, state: State, now: float) -> str:
    if state.context.hands_off:
        return "hands_off"
    if not state.occupied:
        return "unknown_presence" if state.occupied is None else "vacant"
    if state.context.leaving:
        return "vacancy_countdown"
    if state.context.holds:
        return "manual_lights"
    if not state.light_on and not needs_light(policy, state, now):
        return "daylight"
    return "mode" if state.context.mode else "occupied"
