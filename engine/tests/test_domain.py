from collections.abc import MutableMapping
from dataclasses import replace
from datetime import datetime, time
from typing import cast
from zoneinfo import ZoneInfo

import pytest

from circadia.domain import (
    ApplyScene,
    Event,
    LightCommand,
    ManualLightChangeEvent,
    PauseAutomaticScenesEvent,
    Policy,
    ResumeAutomaticScenesEvent,
    RoomRules,
    SceneRequestedEvent,
    ScheduledChange,
    SensorAvailabilityEvent,
    SensorReportEvent,
    State,
    TickEvent,
    TurnOff,
    ZigbeeBridgeAvailabilityEvent,
    ZoneRule,
    decide,
)

POLICY = Policy(
    sensors=frozenset({"pir", "a", "b"}),
    presence=frozenset({"a", "b"}),
    vacancy_timeout_seconds=30,
    scene_pause_seconds=600,
    daylight=100,
    schedule=((time(7), "day"), (time(20), "night")),
)
READY = State(zigbee_bridge_online=True, online_sensors=POLICY.sensors)


def step(
    state: State, event: Event, now: float = 0, hour: int = 12
) -> tuple[State, LightCommand | None]:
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


@pytest.mark.parametrize("source", ["a", "b"])
def test_older_lux_cannot_replace_the_latest_room_reading_on_entry(source: str) -> None:
    state, _ = step(READY, SensorReportEvent("a", active=None, lux=500), 10)
    delayed = SensorReportEvent(source, active=True, lux=5, lux_age_seconds=8)
    state, command = step(state, delayed, 12)
    assert state.occupied and command is None
    assert state.context.ambient and state.context.ambient.sensor == "a"
    assert state.context.ambient.lux == 500 and state.context.ambient.at == 10
    state, command = step(state, SensorReportEvent(source, active=True, lux=5), 13)
    assert command == ApplyScene("day")


def test_motion_on_while_presence_unknown_cannot_time_out() -> None:
    state, command = step(READY, SensorReportEvent("pir", active=True, lux=40))
    assert command == ApplyScene("day")
    state = replace(state, light_on=True, applied_scene="day")
    assert step(state, TickEvent(), 10000)[1] is None
    state, _ = step(state, SensorReportEvent("a", active=False), 10001)
    assert state.vacancy_deadline is None
    state, _ = step(state, SensorReportEvent("b", active=False), 10002)
    assert state.vacancy_deadline == 10032


def test_any_presence_holds_and_new_motion_extends_timeout() -> None:
    state = replace(
        READY, light_on=True, applied_scene="day", schedule_scene_at_last_write="day"
    )
    reports = [
        SensorReportEvent("a", active=True),
        SensorReportEvent("b", active=True),
        SensorReportEvent("a", active=False),
    ]
    for moment, report in enumerate(reports):
        state, command = step(state, report, moment)
        assert state.vacancy_deadline is None and command is None
    assert step(state, TickEvent(), 2000)[1] is None
    state, _ = step(state, SensorReportEvent("b", active=False), 2001)
    assert state.vacancy_deadline == 2031
    state, _ = step(state, SensorReportEvent("pir", active=True), 2030)
    assert step(state, TickEvent(), 2031)[1] is None
    state, command = step(state, TickEvent(), 2060)
    assert command == TurnOff() and state.occupied is False


@pytest.mark.parametrize("failed", [None, "pir", "a", "b"])
def test_failure_invalidates_deadline_and_requires_fresh_evidence(
    failed: str | None,
) -> None:
    state = replace(
        READY,
        light_on=True,
        occupied=True,
        vacancy_deadline=20,
        readings={"a": False, "b": False},
    )
    outage = (
        ZigbeeBridgeAvailabilityEvent(online=False)
        if failed is None
        else SensorAvailabilityEvent(failed, online=False)
    )
    state, _ = step(state, outage, 19)
    assert state.light_on and state.vacancy_deadline is None
    assert step(state, TickEvent(), 30)[1] is None
    state, _ = step(state, ZigbeeBridgeAvailabilityEvent(online=True), 40)
    for sensor in POLICY.sensors:
        state, _ = step(state, SensorAvailabilityEvent(sensor, online=True), 40)
    assert step(state, TickEvent(), 500)[1] is None
    state, _ = step(state, SensorReportEvent("a", active=False), 501)
    assert state.vacancy_deadline is None
    state, _ = step(state, SensorReportEvent("b", active=False), 502)
    assert state.vacancy_deadline == 532


def test_daylight_and_scene_wrap_across_midnight() -> None:
    state, cmd = step(READY, SensorReportEvent("a", active=True, lux=100))
    assert cmd is None
    state, cmd = step(state, SensorReportEvent("a", active=True, lux=99), hour=1)
    assert cmd == ApplyScene("night")
    state = replace(state, applied_scene="night", light_on=True)
    assert step(state, TickEvent(), hour=7)[1] == ApplyScene("day")


def test_manual_override_survives_time_and_scene_changes_until_confirmed_vacancy() -> (
    None
):
    state = replace(
        READY, occupied=True, light_on=True, schedule_scene_at_last_write="day"
    )
    state, _ = step(state, ManualLightChangeEvent(on=False), 10)
    assert state.manual_override
    state, cmd = step(state, SensorReportEvent("a", active=True), 12)
    assert cmd is None
    state, cmd = step(state, TickEvent(), 1000, hour=20)
    assert state.manual_override and cmd is None
    state, _ = step(state, SensorReportEvent("a", active=False), 1001)
    state, _ = step(state, SensorReportEvent("b", active=False), 1002)
    state, cmd = step(state, TickEvent(), 1032, hour=20)
    assert not state.manual_override and cmd is None
    assert step(state, SensorReportEvent("a", active=True), 1033, hour=20)[
        1
    ] == ApplyScene("night")


def test_motion_only_room_keeps_manual_light_until_explicit_resume() -> None:
    policy = replace(POLICY, presence=frozenset())
    state, _ = decide(policy, READY, ManualLightChangeEvent(on=True), 0, time(12))
    for now in (1, 21, 41):
        state, cmd = decide(
            policy, state, SensorReportEvent("pir", active=True), now, time(12)
        )
        assert state.manual_override and cmd is None
    state, _ = decide(policy, state, ResumeAutomaticScenesEvent(), 42, time(12))
    assert decide(policy, state, TickEvent(), 43, time(20))[1] == ApplyScene("night")


@pytest.mark.parametrize("on", [True, False])
def test_motion_only_manual_choice_ends_with_the_visit(on: bool) -> None:
    policy = replace(POLICY, presence=frozenset())
    state, _ = decide(policy, READY, ManualLightChangeEvent(on=on), 0, time(12))
    state, cmd = decide(
        policy, state, SensorReportEvent("pir", active=True), 1, time(12)
    )
    assert state.manual_override and cmd is None
    state, cmd = decide(policy, state, TickEvent(), 31, time(12))
    assert not state.manual_override and cmd == (TurnOff() if on else None)
    state = replace(state, light_on=False)
    assert decide(policy, state, SensorReportEvent("pir", active=True), 3601, time(20))[
        1
    ] == ApplyScene("night")


def test_motion_only_room_counts_down_after_an_outage_without_new_reports() -> None:
    policy = replace(POLICY, presence=frozenset())
    state = replace(READY, light_on=True, occupied=True, vacancy_deadline=20)
    state, _ = decide(
        policy, state, ZigbeeBridgeAvailabilityEvent(online=False), 19, time(12)
    )
    state, cmd = decide(policy, state, TickEvent(), 100, time(12))
    assert cmd is None and state.vacancy_deadline is None
    state, _ = decide(
        policy, state, ZigbeeBridgeAvailabilityEvent(online=True), 101, time(12)
    )
    for sensor in POLICY.sensors:
        state, _ = decide(
            policy, state, SensorAvailabilityEvent(sensor, online=True), 101, time(12)
        )
    state, cmd = decide(policy, state, TickEvent(), 101, time(12))
    assert state.vacancy_deadline == 131 and cmd is None
    assert decide(policy, state, TickEvent(), 131, time(12))[1] == TurnOff()


def test_motion_only_room_starts_override_countdown_for_a_chosen_light() -> None:
    policy = replace(POLICY, presence=frozenset())
    state, _ = decide(policy, READY, ManualLightChangeEvent(on=True), 0, time(12))
    state, cmd = decide(policy, state, TickEvent(), 1, time(12))
    assert state.light_on and state.vacancy_deadline == 601 and cmd is None


def test_light_of_unknown_power_is_left_alone() -> None:
    policy = replace(POLICY, presence=frozenset())
    state, _ = decide(policy, READY, TickEvent(), 0, time(12))
    assert state.vacancy_deadline is None
    assert decide(policy, state, TickEvent(), 10000, time(12))[1] is None


def test_vacant_reports_on_startup_do_not_write_unknown_lamps() -> None:
    state, _ = step(READY, SensorReportEvent("a", active=False))
    state, _ = step(state, SensorReportEvent("b", active=False))
    state, cmd = step(state, TickEvent(), 31)
    assert state.occupied is False and cmd is None


@pytest.mark.parametrize(
    "event",
    [ManualLightChangeEvent(on=True), SceneRequestedEvent("night")],
    ids=["app", "request"],
)
def test_light_chosen_for_a_vacant_room_outlasts_the_pause(event: Event) -> None:
    state = replace(
        READY, occupied=False, light_on=False, readings={"a": False, "b": False}
    )
    state, _ = step(state, event, 0)
    state = replace(state, light_on=True)
    state, _ = step(state, TickEvent(), 0)
    assert state.vacancy_deadline == POLICY.scene_pause_seconds
    state, _ = step(state, event, 500)
    state, _ = step(state, TickEvent(), 500)
    assert state.vacancy_deadline == 500 + POLICY.scene_pause_seconds
    state, _ = step(state, SensorReportEvent("a", active=True), 600)
    assert state.vacancy_deadline is None
    state, _ = step(state, SensorReportEvent("a", active=False), 700)
    assert state.vacancy_deadline == 730
    assert step(state, TickEvent(), 730)[1] == TurnOff()


def test_report_before_the_first_tick_keeps_the_pause_for_a_chosen_light() -> None:
    state, _ = step(READY, ManualLightChangeEvent(on=True), 0)
    state, _ = step(state, SensorReportEvent("a", active=False), 1)
    state, _ = step(state, SensorReportEvent("b", active=False), 1)
    assert state.vacancy_deadline == 1 + POLICY.scene_pause_seconds


def test_unknown_presence_keeps_a_manually_lit_room_on() -> None:
    state, _ = step(READY, ManualLightChangeEvent(on=True), 0)
    state, _ = step(state, SensorReportEvent("a", active=False), 1)
    state, cmd = step(state, TickEvent(), 10000)
    assert state.light_on and state.vacancy_deadline is None and cmd is None


def test_requested_scene_is_retried_instead_of_the_schedule() -> None:
    state, cmd = step(replace(READY, occupied=True), SceneRequestedEvent("night"), 0)
    assert cmd == ApplyScene("night")
    failed = replace(state, automatic_scene_retry_at=5)
    assert step(failed, TickEvent(), 4)[1] is None
    assert step(failed, TickEvent(), 5)[1] == ApplyScene("night")
    assert step(failed, TickEvent(), 60)[1] is None


@pytest.mark.parametrize(
    "event", [ManualLightChangeEvent(on=False), ResumeAutomaticScenesEvent()]
)
def test_newer_choice_replaces_a_failed_scene_request(event: Event) -> None:
    state, _ = step(READY, SceneRequestedEvent("night"), 0)
    state, _ = step(replace(state, automatic_scene_retry_at=5), event, 1)
    assert step(state, TickEvent(), 10)[1] is None


def test_explicit_scene_and_override_intents() -> None:
    state, _ = step(READY, PauseAutomaticScenesEvent())
    assert state.automatic_scenes_paused_until == 600
    assert step(state, SceneRequestedEvent("night"))[1] == ApplyScene("night")
    state, _ = step(state, ResumeAutomaticScenesEvent())
    assert state.automatic_scenes_paused_until is None
    assert step(State(), SceneRequestedEvent("day"))[1] is None


def test_daylight_changes_do_not_switch_off_occupied_room() -> None:
    state = replace(
        READY,
        occupied=True,
        light_on=True,
        applied_scene="day",
        schedule_scene_at_last_write="day",
    )
    state, _ = step(state, SensorReportEvent("a", active=None, lux=500))
    assert step(state, TickEvent())[1] is None


def test_offline_radar_cannot_block_entry_or_prove_vacancy() -> None:
    state, _ = step(READY, SensorAvailabilityEvent("b", online=False))
    state, cmd = step(state, SensorReportEvent("pir", active=True, lux=8))
    assert cmd == ApplyScene("day")
    state = replace(state, light_on=True, applied_scene="day")
    state, _ = step(state, SensorReportEvent("a", active=False), 3)
    assert step(state, TickEvent(), 300)[1] is None
    state, _ = step(state, SensorAvailabilityEvent("b", online=True), 301)
    state, _ = step(state, SensorReportEvent("b", active=False), 302)
    assert step(state, TickEvent(), 332)[1] == TurnOff()


def test_offline_door_does_not_forget_a_seated_person() -> None:
    state, _ = step(READY, SensorReportEvent("a", active=True, lux=8))
    state = replace(state, light_on=True, applied_scene="day")
    state, _ = step(state, SensorAvailabilityEvent("pir", online=False), 1)
    assert state.occupied and state.readings == {"a": True}
    assert step(state, TickEvent(), 300, hour=20)[1] == ApplyScene("night")


def test_room_does_not_turn_on_during_confirmed_vacancy_delay() -> None:
    state, _ = step(READY, SensorReportEvent("a", active=True, lux=250))
    state, _ = step(state, SensorReportEvent("b", active=False), 1)
    state, _ = step(state, SensorReportEvent("a", active=False), 2)
    state, _ = step(state, SensorReportEvent("a", active=None, lux=3), 5)
    assert step(state, TickEvent(), 6)[1] is None
    assert step(state, SensorReportEvent("pir", active=True), 7)[1] == ApplyScene("day")


def test_manual_choice_expires_even_while_occupied() -> None:
    policy = replace(POLICY, manual_seconds=60)
    state, _ = step(READY, SensorReportEvent("a", active=True))
    state, _ = decide(policy, state, ManualLightChangeEvent(on=False), 1, time(12))
    assert decide(policy, state, TickEvent(), 60, time(12))[1] is None
    assert decide(policy, state, TickEvent(), 61, time(12))[1] == ApplyScene("day")


def test_a_renamed_zone_rule_keeps_its_dwell_but_new_sensors_restart_it() -> None:
    sofa = ZoneRule("sofa", frozenset({"a"}), ("lamp",), "read", 10, frozenset())
    original = replace(POLICY, rules=RoomRules(zones=(sofa,)))
    renamed = replace(POLICY, rules=RoomRules(zones=(replace(sofa, name="couch"),)))
    rebound = replace(
        POLICY, rules=RoomRules(zones=(replace(sofa, sensors=frozenset({"b"})),))
    )
    state = replace(
        READY, light_on=True, applied_scene="day", schedule_scene_at_last_write="day"
    )
    for sensor in ("a", "b"):
        state, _ = decide(
            original, state, SensorReportEvent(sensor, active=True), 0, time(12)
        )
    _, command = decide(renamed, state, TickEvent(), 10, time(12))
    assert isinstance(command, ApplyScene) and [
        zone.rule for zone in command.zones
    ] == ["couch"]
    assert decide(rebound, state, TickEvent(), 10, time(12))[1] is None


BERLIN = ZoneInfo("Europe/Berlin")


@pytest.mark.parametrize(
    ("hour", "expected"),
    [
        (12, ScheduledChange(datetime(2026, 12, 16, 20, tzinfo=BERLIN), "night")),
        (20, ScheduledChange(datetime(2026, 12, 17, 7, tzinfo=BERLIN), "day")),
        (23, ScheduledChange(datetime(2026, 12, 17, 7, tzinfo=BERLIN), "day")),
    ],
)
def test_next_change_is_the_next_start_of_another_scene(
    hour: int, expected: ScheduledChange
) -> None:
    assert POLICY.next_change(datetime(2026, 12, 16, hour, tzinfo=BERLIN)) == expected


def test_a_schedule_of_one_scene_never_changes() -> None:
    steady = replace(POLICY, schedule=((time(7), "day"), (time(20), "day")))

    assert steady.next_change(datetime(2026, 12, 16, 12, tzinfo=BERLIN)) is None
