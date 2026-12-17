from dataclasses import replace
from datetime import datetime, time

from circadia.domain.commands import ApplyScene, Dim, LightCommand, RestoreManual, TurnOff, Undim
from circadia.domain.events import (
    ContextEvent,
    Event,
    ModeEvent,
    OffRequestedEvent,
    SensorReportEvent,
)
from circadia.domain.lighting import ZoneState
from circadia.domain.policy import Policy
from circadia.domain.state import Decision, State


def zone_command(
    policy: Policy, state: State, command: LightCommand | None, now: float, local: time | datetime
) -> LightCommand | None:
    if not state.occupied or state.context.leaving or state.automatic_scenes_blocked:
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


def adapt_to_daylight(
    policy: Policy, state: State, command: LightCommand | None, now: float, local: time | datetime
) -> LightCommand | None:
    plan = policy.rules.adaptive
    if not plan or state.context.mode or state.scene_override is not None:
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


def active_scene(policy: Policy, state: State, local: time | datetime) -> str:
    mode = state.context.mode
    if mode is not None:
        for name, scene in policy.modes:
            if mode == name:
                return scene
    return policy.scene_at(local)


def with_transition(
    command: LightCommand, policy: Policy, state: State, event: Event
) -> LightCommand:
    fades = policy.transitions
    match command:
        case Dim() | Undim():
            return command
        case TurnOff():
            if (
                state.context.recovery
                or state.scene_override == "manual_off"
                or isinstance(event, OffRequestedEvent)
            ):
                return TurnOff()
            return TurnOff(fades.leave_seconds)
        case RestoreManual():
            return RestoreManual(command.lights, fades.enter_seconds)
        case ApplyScene():
            return _scene_transition(command, policy, state, event)


def observe_zones(policy: Policy, state: State, event: Event, now: float) -> State:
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


def _scene_transition(
    command: ApplyScene, policy: Policy, state: State, event: Event
) -> ApplyScene:
    fades = policy.transitions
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


def wake_up(
    policy: Policy, state: State, command: LightCommand | None, now: float, local: time | datetime
) -> Decision:
    plan, phase_at = policy.rules.wake_up, policy.rules.phase_at
    if plan is None or phase_at is None:
        return state, command
    scene = policy.scene_at(local)
    waking = state.context.waking.observe(plan, phase_at(local), scene, bool(state.occupied), now)
    state = state.with_context(waking=waking)
    levels = waking.levels(plan, scene, now)
    if (
        levels is None
        or state.automatic_scenes_blocked
        or state.context.mode
        or state.context.holds
    ):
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


def _settled(state: State, scene: str) -> bool:
    """The lit lamps show the scene, and no visit end, outage or retry is pending."""
    return (
        state.light_on is True
        and state.applied_scene == scene
        and not state.context.leaving
        and state.context.recovery is None
        and state.automatic_scene_retry_at is None
    )
