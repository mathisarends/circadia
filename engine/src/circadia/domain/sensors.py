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
    presence_detected = any(readings.get(sensor) for sensor in policy.presence)
    all_presence_sensors_reported = policy.presence <= readings.keys()
    if report.active or presence_detected:
        vacancy_deadline = None
        if (
            all_presence_sensors_reported
            and not presence_detected
            and can_clear(policy, state)
        ):
            vacancy_deadline = now + policy.vacancy_timeout_seconds
        kept_off = state.scene_override == "manual_off"
        turn_off_retry_at = state.turn_off_retry_at if kept_off else None
        state = replace(
            state.with_context(leaving=False, warning=False),
            occupied=True,
            vacancy_deadline=vacancy_deadline,
            turn_off_retry_at=turn_off_retry_at,
        )
        if state.light_on or state.automatic_scenes_blocked or state.context.recovery:
            return state, None
        if state.applied_scene == scene and state.schedule_scene_at_last_write == scene:
            return state, None
        if not needs_light(policy, state, now):
            return state, None
        return replace(state, schedule_scene_at_last_write=scene), ApplyScene(scene)
    if (
        all_presence_sensors_reported
        and can_clear(policy, state)
        and state.vacancy_deadline is None
        and state.occupied is not False
    ):
        state = replace(
            state.with_context(leaving=bool(policy.presence)),
            vacancy_deadline=now + vacancy_delay_seconds(policy, state),
        )
    elif (
        state.occupied
        and all_presence_sensors_reported
        and report.sensor in policy.presence
    ):
        state = state.with_context(leaving=True)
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
    if (
        state.occupied
        or state.scene_override == "manual_off"
        or (state.scene_override is None and not state.context.holds)
    ):
        return policy.vacancy_timeout_seconds
    return max(policy.vacancy_timeout_seconds, policy.scene_pause_seconds)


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
    if (
        previous is not None
        and previous.sensor == report.sensor
        and previous.dark
        and at - previous.at <= policy.ambient.max_age_seconds
    ):
        dark_below += policy.ambient.hysteresis_lux
    return state.with_context(
        ambient=AmbientReading(report.sensor, lux, at, lux < dark_below)
    )
