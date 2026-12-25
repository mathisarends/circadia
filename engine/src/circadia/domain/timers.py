from dataclasses import replace

from circadia.domain.commands import (
    WARNING_FADE_SECONDS,
    ApplyScene,
    Dim,
    RestoreManual,
    TurnOff,
)
from circadia.domain.controls import Inputs
from circadia.domain.manual import pending_scene
from circadia.domain.policy import Policy
from circadia.domain.sensors import can_clear, needs_light, vacancy_delay_seconds
from circadia.domain.state import Decision, Recovery, State


def tick(policy: Policy, state: State, now: float, scene: str) -> Decision:
    if state.vacancy_deadline is not None and now >= state.vacancy_deadline:
        return _end_countdown(policy, state, now)
    if state.turn_off_retry_at is not None and now >= state.turn_off_retry_at:
        return _retry_turn_off(state)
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
    return _follow_schedule(policy, state, now, scene)


def _end_countdown(policy: Policy, state: State, now: float) -> Decision:
    if _should_warn(policy, state):
        seconds = policy.transitions.warn_seconds
        state = replace(
            state.with_context(warning=True), vacancy_deadline=now + seconds
        )
        return state, Dim(transition_seconds=min(WARNING_FADE_SECONDS, seconds))
    return _turn_off_vacant_room(replace(state, occupied=False, vacancy_deadline=None))


def _retry_turn_off(state: State) -> Decision:
    if state.scene_override == "manual_off":
        return replace(state, turn_off_retry_at=None), TurnOff()
    return _turn_off_vacant_room(state)


def _follow_schedule(policy: Policy, state: State, now: float, scene: str) -> Decision:
    if not state.in_use or state.automatic_scenes_blocked:
        return state, None
    lit_before = state.applied_scene is not None or bool(state.context.holds)
    if lit_before and state.schedule_scene_at_last_write == scene:
        return state, None
    if state.light_on or needs_light(policy, state, now):
        return replace(state, schedule_scene_at_last_write=scene), ApplyScene(scene)
    return state, None


def _should_warn(policy: Policy, state: State) -> bool:
    context = state.context
    if not policy.transitions.warn_seconds or context.warning:
        return False
    if state.light_on is not True or context.hands_off or context.recovery is not None:
        return False
    if state.applied_scene is None or context.holds or context.control.applied:
        return True
    scenes = {state.applied_scene, *(choice.scene for choice in context.zones.applied)}
    return not scenes <= policy.transitions.faint_scenes


def _reconcile(
    policy: Policy, state: State, now: float, scene: str, recovery: Recovery
) -> Decision:
    if now < recovery.at:
        return state, None
    if state.scene_override is not None:
        return _reconcile_override(state, now, recovery)
    held = recovery.lights.issubset(hold.light for hold in state.context.holds)
    if state.context.hands_off or (state.in_use and held):
        return state, RestoreManual(recovery.lights)
    if state.occupied is None or state.context.leaving:
        return state, None
    if state.occupied and (state.light_on or needs_light(policy, state, now)):
        return replace(state, schedule_scene_at_last_write=scene), ApplyScene(scene)
    return state, TurnOff()


def _reconcile_override(state: State, now: float, recovery: Recovery) -> Decision:
    if state.scene_override == "manual_off":
        return state, TurnOff()
    if not state.manual_override:
        return state.with_context(recovery=None), None
    if state.applied_scene is None:
        return state, RestoreManual(recovery.lights)
    request = pending_scene(state.applied_scene, now)
    return replace(state, scene_override=request), ApplyScene(request.scene)


def _start_missing_countdown(policy: Policy, state: State, now: float) -> State:
    if state.occupied or state.light_on is None or state.context.hands_off:
        return state
    if state.vacancy_deadline is not None or state.turn_off_retry_at is not None:
        return state
    if not can_clear(policy, state) or not (state.light_on or state.adjusted_by_hand):
        return state
    if any(state.readings.get(sensor) is not False for sensor in policy.presence):
        return state
    return replace(state, vacancy_deadline=now + vacancy_delay_seconds(policy, state))


def _turn_off_vacant_room(state: State) -> Decision:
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
