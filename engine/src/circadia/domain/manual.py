from dataclasses import replace

from circadia.domain.commands import ApplyScene
from circadia.domain.events import ManualLightChangeEvent
from circadia.domain.policy import Policy
from circadia.domain.state import Decision, LampHold, SceneRequest, State

_SCENE_REQUEST_LIFETIME_SECONDS = 60


def request_scene(policy: Policy, state: State, scene: str, now: float, scheduled: str) -> Decision:
    state = replace(
        state.with_context(manual_until=_manual_until(policy, now), recovery=None, holds=()),
        schedule_scene_at_last_write=scheduled,
        scene_override=pending_scene(scene, now),
        vacancy_deadline=_deadline_after_choice(state),
        turn_off_retry_at=None,
    )
    return state, ApplyScene(scene)


def pending_scene(scene: str, now: float) -> SceneRequest:
    return SceneRequest(scene, now + _SCENE_REQUEST_LIFETIME_SECONDS)


def adjust_light(
    policy: Policy, state: State, event: ManualLightChangeEvent, now: float, scene: str
) -> State:
    # A confirmed whole-room off, a one-lamp room and unscoped reports retain
    # room semantics. Editing a deliberate room choice does not release it.
    light = event.light
    if event.on is False or light is None or len(policy.lights) < 2 or state.manual_override:
        return manual_change(policy, state, event.on, now)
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


def manual_change(policy: Policy, state: State, on: bool | None, now: float) -> State:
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
    return resume(choice) if off and state.occupied is False else choice


def resume(state: State) -> State:
    manual = state.manual_override or bool(state.context.holds)
    return replace(
        state.with_context(manual_until=None, holds=()),
        scene_override=None,
        applied_scene=None if manual else state.applied_scene,
        schedule_scene_at_last_write=None if manual else state.schedule_scene_at_last_write,
        turn_off_retry_at=None if state.scene_override == "manual_off" else state.turn_off_retry_at,
        automatic_scene_retry_at=None if state.manual_override else state.automatic_scene_retry_at,
    )


def _manual_until(policy: Policy, now: float) -> float | None:
    seconds = policy.manual_seconds
    return None if seconds is None else now + seconds


def _deadline_after_choice(state: State) -> float | None:
    return state.vacancy_deadline if state.occupied else None
