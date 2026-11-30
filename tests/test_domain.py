from collections.abc import MutableMapping
from dataclasses import replace
from datetime import time
from typing import cast

import pytest

from circadia.domain import (
    Availability,
    Command,
    Event,
    Intent,
    IntentKind,
    Manual,
    Policy,
    Report,
    State,
    Tick,
    decide,
)

POLICY = Policy(
    sensors=frozenset({"pir", "a", "b"}),
    presence=frozenset({"a", "b"}),
    timeout_seconds=30,
    override_timeout_seconds=600,
    daylight=100,
    schedule=((time(7), "day"), (time(20), "night")),
)
READY = State(bridge=True, online=POLICY.sensors)


def step(
    state: State, event: Event, now: float = 0, hour: int = 12
) -> tuple[State, Command | None]:
    return decide(POLICY, state, event, now, time(hour))


def test_state_keeps_its_own_read_only_sensor_snapshot() -> None:
    readings = {"pir": True}
    battery = {"pir": 80.0}
    state = State(readings=readings, battery=battery)

    readings["pir"] = False
    battery["pir"] = 20.0
    assert state.readings == {"pir": True}
    assert state.battery == {"pir": 80.0}

    readings_view = cast(MutableMapping[str, bool], state.readings)
    battery_view = cast(MutableMapping[str, float], state.battery)
    with pytest.raises(TypeError):
        readings_view["pir"] = False
    with pytest.raises(TypeError):
        battery_view["pir"] = 20.0


def test_motion_on_while_presence_unknown_cannot_time_out() -> None:
    state, command = step(READY, Report("pir", True, 40))
    assert command == Command("day")
    state = replace(state, light_on=True, scene="day")
    assert step(state, Tick(), 10000)[1] is None
    state, _ = step(state, Report("a", False), 10001)
    assert state.off_at is None
    state, _ = step(state, Report("b", False), 10002)
    assert state.off_at == 10032


def test_any_presence_holds_and_new_motion_extends_timeout() -> None:
    state = replace(READY, light_on=True, scene="day", scheduled="day")
    for moment, report in enumerate([Report("a", True), Report("b", True), Report("a", False)]):
        state, command = step(state, report, moment)
        assert state.off_at is None and command is None
    assert step(state, Tick(), 2000)[1] is None
    state, _ = step(state, Report("b", False), 2001)
    assert state.off_at == 2031
    state, _ = step(state, Report("pir", True), 2030)
    assert step(state, Tick(), 2031)[1] is None
    state, command = step(state, Tick(), 2060)
    assert command == Command(None) and state.occupied is False


@pytest.mark.parametrize("failed", [None, "pir", "a", "b"])
def test_failure_invalidates_deadline_and_requires_fresh_evidence(failed: str | None) -> None:
    state = replace(
        READY, light_on=True, occupied=True, off_at=20, readings={"a": False, "b": False}
    )
    state, _ = step(state, Availability(failed, False), 19)
    assert state.light_on and state.off_at is None
    assert step(state, Tick(), 30)[1] is None
    for sensor in (None, "pir", "a", "b"):
        state, _ = step(state, Availability(sensor, True), 40)
    assert step(state, Tick(), 500)[1] is None
    state, _ = step(state, Report("a", False), 501)
    assert state.off_at is None
    state, _ = step(state, Report("b", False), 502)
    assert state.off_at == 532


def test_daylight_and_scene_wrap_across_midnight() -> None:
    state, cmd = step(READY, Report("a", True, 100))
    assert cmd is None
    state, cmd = step(state, Report("a", True, 99), hour=1)
    assert cmd == Command("night")
    state = replace(state, scene="night", light_on=True)
    assert step(state, Tick(), hour=7)[1] == Command("day")


def test_manual_override_until_timeout_or_confirmed_vacancy() -> None:
    state = replace(READY, occupied=True, light_on=True, scheduled="day")
    state, _ = step(state, Manual(False), 10)
    assert state.override_until == 610
    state, cmd = step(state, Report("a", True), 12)
    assert cmd is None
    assert step(state, Tick(), 609)[1] is None
    assert step(state, Tick(), 610)[1] == Command("day")
    state, _ = step(state, Report("a", False), 50)
    state, _ = step(state, Report("b", False), 51)
    state, cmd = step(state, Tick(), 81)
    assert state.override_until is None and cmd is None


def test_explicit_scene_and_override_intents() -> None:
    state, _ = step(READY, Intent(IntentKind.SET_OVERRIDE))
    assert state.override_until == 600
    assert step(state, Intent(IntentKind.SCENE, "night"))[1] == Command("night")
    state, _ = step(state, Intent(IntentKind.CLEAR_OVERRIDE))
    assert state.override_until is None
    assert step(State(), Intent(IntentKind.SCENE, "day"))[1] is None


def test_daylight_changes_do_not_switch_off_occupied_room() -> None:
    state = replace(READY, occupied=True, light_on=True, scene="day", scheduled="day")
    state, _ = step(state, Report("a", None, 500))
    assert step(state, Tick())[1] is None
