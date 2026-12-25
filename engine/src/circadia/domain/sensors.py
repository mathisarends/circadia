from dataclasses import replace

from circadia.domain.commands import ApplyScene
from circadia.domain.events import SensorReportEvent
from circadia.domain.policy import Policy
from circadia.domain.state import AmbientReading, Decision, State


def sensor_report(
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
    if report.active or _presence_detected(policy, state):
        return _light_occupied_room(policy, _occupy(policy, state, now), now, scene)
    if policy.presence <= readings.keys():
        state = _start_vacancy(policy, state, report.sensor, now)
    return state, None


def recheck_daylight(policy: Policy, state: State) -> State:
    ambient = state.context.ambient
    if ambient is None or policy.ambient.sensor not in (None, ambient.sensor):
        return state.with_context(ambient=None, lux=None)
    dark = policy.daylight is None or ambient.lux < policy.daylight
    return state.with_context(ambient=replace(ambient, dark=dark))


def needs_light(policy: Policy, state: State, now: float) -> bool:
    if state.context.mode is not None or policy.daylight is None:
        return True
    sample = state.context.ambient
    return (
        sample is None
        or now - sample.at > policy.ambient.max_age_seconds
        or sample.dark
    )


def can_clear(policy: Policy, state: State) -> bool:
    all_presence_sensors_online = policy.presence <= state.online_sensors
    return all_presence_sensors_online and bool(policy.sensors & state.online_sensors)


def vacancy_delay_seconds(policy: Policy, state: State) -> float:
    timeout_seconds = policy.vacancy_timeout_seconds
    if state.occupied or state.scene_override == "manual_off":
        return timeout_seconds
    if state.scene_override is None and not state.context.holds:
        return timeout_seconds
    return max(timeout_seconds, policy.scene_pause_seconds)


def _occupy(policy: Policy, state: State, now: float) -> State:
    all_presence_sensors_clear = (
        policy.presence <= state.readings.keys()
        and not _presence_detected(policy, state)
    )
    vacancy_deadline = None
    if all_presence_sensors_clear and can_clear(policy, state):
        vacancy_deadline = now + policy.vacancy_timeout_seconds
    kept_off = state.scene_override == "manual_off"
    turn_off_retry_at = state.turn_off_retry_at if kept_off else None
    return replace(
        state.with_context(leaving=False, warning=False),
        occupied=True,
        vacancy_deadline=vacancy_deadline,
        turn_off_retry_at=turn_off_retry_at,
    )


def _presence_detected(policy: Policy, state: State) -> bool:
    return any(state.readings.get(sensor) for sensor in policy.presence)


def _light_occupied_room(
    policy: Policy, state: State, now: float, scene: str
) -> Decision:
    if state.light_on or state.automatic_scenes_blocked or state.context.recovery:
        return state, None
    written = state.applied_scene == scene == state.schedule_scene_at_last_write
    if written or not needs_light(policy, state, now):
        return state, None
    return replace(state, schedule_scene_at_last_write=scene), ApplyScene(scene)


def _start_vacancy(policy: Policy, state: State, sensor: str, now: float) -> State:
    waiting = state.vacancy_deadline is None and state.occupied is not False
    if waiting and can_clear(policy, state):
        return replace(
            state.with_context(leaving=bool(policy.presence)),
            vacancy_deadline=now + vacancy_delay_seconds(policy, state),
        )
    if state.occupied and sensor in policy.presence:
        return state.with_context(leaving=True)
    return state


def _observe_lux(
    policy: Policy, state: State, report: SensorReportEvent, now: float
) -> State:
    lux = report.lux
    assert lux is not None
    state = state.with_context(lux=lux)
    at = now - report.lux_age_seconds
    if (
        policy.rules.adaptive
        and report.lux_age_seconds <= policy.ambient.max_age_seconds
    ):
        control = state.context.control.observe(
            policy.rules.adaptive, lux, at, policy.ambient.max_age_seconds
        )
        state = state.with_context(control=control)
    lit_by_own_lamps = state.light_on or state.context.fading_until is not None
    if lit_by_own_lamps:
        return state
    previous = state.context.ambient
    dark_below = float("inf") if policy.daylight is None else policy.daylight
    if previous is not None and at < previous.at:
        return state
    if previous is not None and previous.still_dark(
        report.sensor, at, policy.ambient.max_age_seconds
    ):
        dark_below += policy.ambient.hysteresis_lux
    return state.with_context(
        ambient=AmbientReading(report.sensor, lux, at, lux < dark_below)
    )
