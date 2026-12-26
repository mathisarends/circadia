from dataclasses import replace
from datetime import datetime

from circadia.heating.commands import AskThermostats, HeatingCommand, SetTemperature
from circadia.heating.events import (
    BridgeAvailabilityEvent,
    Event,
    OverrideEvent,
    PresenceEvent,
    ThermostatAvailabilityEvent,
    ThermostatReportEvent,
)
from circadia.heating.policy import Policy, seconds_between
from circadia.heating.state import Early, Hold, State, Thermostat
from circadia.heating.target import automatic_target, target_at
from circadia.heating.window import AIRING_TEMPERATURE, Window

_ANSWER_SECONDS = 30
_TURNING_SECONDS = 10
_FIRST_RETRY_SECONDS = 60
_MAX_RETRY_SECONDS = 1800

type Decision = tuple[State, HeatingCommand | None]


def decide(
    plan: Policy, state: State, event: Event, now: float, local: datetime
) -> Decision:
    state = _expire(plan, state, now, local)
    match event:
        case BridgeAvailabilityEvent(online=online):
            return _bridge(plan, state, now, online=online)
        case ThermostatAvailabilityEvent(thermostat=address, online=online):
            known = state.thermostat(address)
            state = state.with_thermostat(address, replace(known, online=online))
        case ThermostatReportEvent():
            state = _report(plan, state, event, now, local)
        case PresenceEvent(home=home):
            state = _presence(plan, state, now, local, home=home)
        case OverrideEvent() if state.hold is None or state.hold.remote:
            if event.temperature is None:
                state = replace(state, hold=None)
            elif event.until > now:
                state = replace(
                    state, hold=Hold(event.temperature, now, event.until, remote=True)
                )
    return _steer(plan, state, now, local)


def _expire(policy: Policy, state: State, now: float, local: datetime) -> State:
    state = _expire_windows(policy, state, now)
    hold = state.hold
    if hold is not None:
        expired = (
            now >= hold.until
            if hold.until is not None
            else hold.phase != _phase(policy, local)
        )
        if expired:
            state = replace(state, hold=None)
    if state.early is not None and local >= state.early.until:
        state = replace(state, early=None)
    if state.away_at is not None and now >= state.away_at:
        state = replace(state, away=True, away_at=None, hold=None, early=None)
    return state


def _expire_windows(policy: Policy, state: State, now: float) -> State:
    for address, valve in state.thermostats.items():
        window = valve.window
        if not window.history:
            continue
        if not policy.window_detection or (window.until and now >= window.until):
            state = state.with_thermostat(address, replace(valve, window=Window()))
    return state


def _report(
    policy: Policy,
    state: State,
    report: ThermostatReportEvent,
    now: float,
    local: datetime,
) -> State:
    known = state.thermostat(report.thermostat)
    if report.local_temperature is not None:
        known = replace(
            known,
            local_temperature=report.local_temperature,
            measured_at=report.observed_at,
        )
    if report.switched_off is not None:
        known = replace(known, switched_off=report.switched_off)
    if known.switched_off:
        known = replace(known, window=Window())
    elif policy.window_detection and report.local_temperature is not None:
        window = known.window.observe(now, report.local_temperature)
        known = replace(known, window=window)
    turned = False
    if report.temperature is not None:
        known, turned = _observe(known, report.temperature)
    state = state.with_thermostat(report.thermostat, known)
    if not turned or known.switched_off or report.temperature is None:
        return state
    if state.airing and report.temperature == AIRING_TEMPERATURE:
        return state
    if report.temperature == automatic_target(policy, state, local).temperature:
        return replace(state, hold=None)
    until = None if policy.manual_seconds is None else now + policy.manual_seconds
    hold = Hold(
        report.temperature, now + _TURNING_SECONDS, until, _phase(policy, local)
    )
    return replace(state, hold=hold)


def _phase(policy: Policy, local: datetime) -> datetime | None:
    if len(policy.schedule) == 1 and policy.calendar is None:
        return None
    return policy.current_entry(local)[0]


def _bridge(policy: Policy, state: State, now: float, *, online: bool) -> Decision:
    returned = online and not state.bridge_online
    state = replace(state, bridge_online=online)
    asked = frozenset(
        address
        for address in policy.thermostats
        if returned or state.thermostat(address).temperature is None
    )
    if not online or not asked:
        return state, None
    return replace(state, answers_until=now + _ANSWER_SECONDS), AskThermostats(asked)


def _presence(
    policy: Policy, state: State, now: float, local: datetime, *, home: bool | None
) -> State:
    if home is None:
        return replace(state, away_at=None)
    if not home:
        if state.away or state.away_at is not None:
            return state
        return replace(state, away_at=now + policy.away_after_seconds)
    if state.away:
        hold = state.hold
        if policy.manual_seconds is None and hold and not hold.remote:
            hold = None
        state = replace(state, away=False, early=_early(policy, local), hold=hold)
    return replace(state, away_at=None)


def _early(policy: Policy, local: datetime) -> Early | None:
    change = policy.next_change(local)
    if change is None:
        return None
    until, temperature = change
    cooler = temperature < policy.temperature_at(local)
    if cooler and seconds_between(local, until) <= policy.lower_early_seconds:
        return Early(temperature, until)
    return None


def _observe(known: Thermostat, reported: float) -> tuple[Thermostat, bool]:
    expected = known.sent[0] if known.sent else None
    if reported == known.temperature and reported != expected:
        return known, False
    if reported in known.sent:
        rest = known.sent[known.sent.index(reported) + 1 :]
        return replace(known, temperature=reported, sent=rest), False
    return replace(known, temperature=reported), known.temperature is not None


def _steer(policy: Policy, state: State, now: float, local: datetime) -> Decision:
    if not state.bridge_online or (
        state.hold is not None and now < state.hold.share_at
    ):
        return state, None
    target = target_at(policy, state, local).temperature
    due = frozenset(
        address
        for address in policy.thermostats
        if _is_due(state.thermostat(address), target, now, state.answers_until)
    )
    if not due:
        return state, None
    for address in due:
        state = state.with_thermostat(
            address, _sending(state.thermostat(address), target, now)
        )
    return state, SetTemperature(target, due)


def _is_due(known: Thermostat, target: float, now: float, answers_until: float) -> bool:
    if not known.online or known.switched_off:
        return False
    if known.sent:
        return known.sent[-1] != target or now >= known.retry_at
    if known.temperature is None:
        return now >= answers_until
    return known.temperature != target


def _sending(known: Thermostat, target: float, now: float) -> Thermostat:
    repeated = bool(known.sent) and known.sent[-1] == target
    attempts = known.attempts + 1 if repeated else 0
    delay_seconds = min(_FIRST_RETRY_SECONDS * 2**attempts, _MAX_RETRY_SECONDS)
    return replace(
        known,
        sent=(target,) if repeated else (*known.sent, target),
        attempts=attempts,
        retry_at=now + delay_seconds,
    )
