from dataclasses import replace
from datetime import UTC, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from homes import example

from circadia.adapters.journal import JsonLog
from circadia.adapters.offline import NoPublisher, RecordingLights, VirtualClock
from circadia.adapters.room_api import RequestDecoder, state_payload
from circadia.application import Engine
from circadia.config import Config, load
from circadia.domain import (
    ApplyScene,
    LightAvailabilityEvent,
    LightCommand,
    ManualLightChangeEvent,
    ModeEvent,
    OffRequestedEvent,
    RestoreManual,
    ResumeAutomaticScenesEvent,
    SceneRequestedEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    State,
    TickEvent,
    TurnOff,
    ZigbeeBridgeAvailabilityEvent,
    decide,
    reason,
)

ROOM = "wohnzimmer"
HOME = load(Path("config/ambient.yml"))
SOFA = HOME.rooms[ROOM].settings.sensors["sofa"].zigbee
TABLE = HOME.rooms[ROOM].settings.sensors["esstisch"].zigbee
DOOR = HOME.rooms[ROOM].settings.sensors["eingang"].zigbee
FLOOR = str(HOME.rooms[ROOM].settings.lamps["stehlampe"].hue)
TV = str(HOME.rooms[ROOM].settings.lamps["tv_licht"].hue)


async def occupied(
    config: Config = HOME,
) -> tuple[Engine, VirtualClock, RecordingLights]:
    clock = VirtualClock(
        datetime(2026, 12, 12, 18, tzinfo=UTC), ZoneInfo(config.timezone)
    )
    lamps = RecordingLights()
    engine = Engine(config.policies(), clock, lamps, NoPublisher(), JsonLog(clock))
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(online=True))
    for sensor in config.sensors_for(ROOM):
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, online=True))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    return engine, clock, lamps


async def test_adjusted_lamp_survives_phase_and_recovery_then_releases_on_vacancy() -> (
    None
):
    engine, clock, lamps = await occupied()
    protected = frozenset({FLOOR})
    await engine.handle(
        ROOM,
        ManualLightChangeEvent(
            on=True, light=FLOOR, properties=frozenset({"brightness"})
        ),
    )
    await engine.handle(
        ROOM,
        ManualLightChangeEvent(on=True, light=FLOOR, properties=frozenset({"color"})),
    )
    clock.seconds = 5 * 3600
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("orientierung", 900, protected))
    payload = state_payload(
        engine.states[ROOM],
        policy=engine.policy(ROOM),
        zigbee_is_ready=True,
        observed=clock.local(),
        elapsed=clock.seconds,
    )
    assert not payload["manual_override"] and payload["reason"] == "manual_lights"
    assert payload["manual_lights"] == {
        FLOOR: {
            "properties": ["brightness", "color"],
            "until": None,
            "release": "vacancy or clear_override",
        }
    }
    for light in (FLOOR, TV):
        await engine.handle(ROOM, LightAvailabilityEvent(light, online=False))
        await engine.handle(ROOM, LightAvailabilityEvent(light, online=True))
    clock.seconds += 1
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (
        ROOM,
        ApplyScene("orientierung", 0.2, protected, protected),
    )
    for sensor in (TABLE, SOFA):
        await engine.handle(ROOM, SensorReportEvent(sensor, active=False))
    clock.seconds += 300
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, TurnOff(8))
    assert not engine.states[ROOM].context.holds
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    assert lamps.commands[-1] == (ROOM, ApplyScene("orientierung", 0.2))


async def test_local_holds_expire_independently_and_resume_reapplies_the_scene() -> (
    None
):
    engine, clock, lamps = await occupied()
    policy = replace(engine.policy(ROOM), manual_seconds=30)
    engine.update_policies({ROOM: policy}, changed_scenes={})
    await engine.handle(
        ROOM,
        ManualLightChangeEvent(
            on=True, light=FLOOR, properties=frozenset({"brightness"})
        ),
    )
    clock.seconds = 10
    await engine.handle(
        ROOM, ManualLightChangeEvent(on=True, light=TV, properties=frozenset({"power"}))
    )
    await engine.handle(ROOM, TickEvent())
    assert len(lamps.commands) == 1
    clock.seconds = 30
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("abendrot", 900, frozenset({TV})))
    await engine.handle(ROOM, ResumeAutomaticScenesEvent())
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("abendrot", 0.2))


async def test_explicit_room_scene_and_whole_room_off_replace_per_lamp_choices() -> (
    None
):
    engine, _, lamps = await occupied()
    await engine.handle(
        ROOM,
        ManualLightChangeEvent(on=True, light=FLOOR, properties=frozenset({"power"})),
    )
    await engine.handle(ROOM, SceneRequestedEvent("hell"))
    assert lamps.commands[-1] == (ROOM, ApplyScene("hell", 0.2))
    assert engine.states[ROOM].manual_override and not engine.states[ROOM].context.holds
    await engine.handle(
        ROOM,
        ManualLightChangeEvent(on=False, light=TV, properties=frozenset({"power"})),
    )
    await engine.handle(ROOM, ModeEvent("movie"))
    assert engine.states[ROOM].scene_override == "manual_off"
    assert len(lamps.commands) == 2


async def test_manual_brightness_and_smart_off_survive_activity_until_everyone_leaves() -> (
    None
):
    engine, clock, lamps = await occupied()
    await engine.handle(ROOM, ManualLightChangeEvent())
    clock.seconds = 5 * 3600
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, SensorReportEvent(DOOR, active=True))
    assert engine.states[ROOM].light_on and engine.states[ROOM].manual_override
    await engine.handle(ROOM, ManualLightChangeEvent(on=False))
    await engine.handle(ROOM, ManualLightChangeEvent())
    await engine.handle(ROOM, ModeEvent("movie"))
    await engine.handle(ROOM, SensorReportEvent(TABLE, active=True))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=False))
    clock.seconds += 300
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].vacancy_deadline is None
    await engine.handle(ROOM, SensorReportEvent(TABLE, active=False))
    clock.seconds += 299
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].manual_override
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=False))
    clock.seconds += 300
    await engine.handle(ROOM, TickEvent())
    assert (
        engine.states[ROOM].occupied is False
        and not engine.states[ROOM].manual_override
    )
    assert lamps.commands == [(ROOM, ApplyScene("abendrot", 0.2))]
    await engine.handle(ROOM, SensorReportEvent(DOOR, active=True))
    assert lamps.commands[-1] == (ROOM, ApplyScene("kino", 0.2))


async def test_mqtt_off_can_be_reversed_by_a_new_manual_choice_or_explicit_resume() -> (
    None
):
    engine, _, lamps = await occupied()
    topic = f"circadia/rooms/{ROOM}/intent"
    requests = RequestDecoder(HOME)
    assert requests.decode(topic, b'{"action":"off"}', retained=True) == []
    with pytest.raises(ValueError):
        requests.decode(topic, b'{"action":"off","scene":"hell"}')
    for room, event in requests.decode(topic, b'{"action":"off"}'):
        await engine.handle(room, event)
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    assert lamps.commands[-1] == (ROOM, TurnOff())
    await engine.handle(ROOM, ManualLightChangeEvent(on=True))
    assert engine.states[ROOM].light_on and engine.states[ROOM].manual_override
    await engine.handle(ROOM, SceneRequestedEvent("hell"))
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("hell", 0.2))
    await engine.handle(ROOM, ResumeAutomaticScenesEvent())
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("abendrot", 0.2))


@pytest.mark.parametrize("outage", [None, "sensor", "bridge"])
async def test_mqtt_off_failure_retries_without_ending_the_visit(
    outage: str | None,
) -> None:
    engine, clock, lamps = await occupied()
    lamps.available = False
    await engine.handle(ROOM, OffRequestedEvent())
    if outage == "sensor":
        await engine.handle(ROOM, SensorAvailabilityEvent(SOFA, online=False))
        await engine.handle(ROOM, SensorAvailabilityEvent(SOFA, online=True))
    elif outage == "bridge":
        await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(online=False))
        await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(online=True))
        for sensor in HOME.sensors_for(ROOM):
            await engine.handle(ROOM, SensorAvailabilityEvent(sensor, online=True))
    await engine.handle(ROOM, SensorReportEvent(DOOR, active=True))
    lamps.available = True
    clock.seconds = 4
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands == [(ROOM, ApplyScene("abendrot", 0.2))]
    clock.seconds = 5
    await engine.handle(ROOM, TickEvent())
    clock.seconds = 6
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands == [(ROOM, ApplyScene("abendrot", 0.2)), (ROOM, TurnOff())]
    assert engine.states[ROOM].manual_override and engine.states[ROOM].occupied
    await engine.handle(ROOM, ResumeAutomaticScenesEvent())
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("abendrot", 0.2))


@pytest.mark.parametrize(
    ("choice", "expected_reason", "expected_command"),
    [
        (None, "occupied", ApplyScene("orientierung", 0.2)),
        (ManualLightChangeEvent(on=False), "manual_off", TurnOff()),
        (
            ManualLightChangeEvent(on=True),
            "manual",
            RestoreManual(frozenset({FLOOR, TV}), 0.2),
        ),
        (SceneRequestedEvent("hell"), "manual", ApplyScene("hell", 0.2)),
    ],
)
async def test_restore_coalesces_lamps_and_respects_the_current_choice(
    choice: ManualLightChangeEvent | SceneRequestedEvent | None,
    expected_reason: str,
    expected_command: LightCommand,
) -> None:
    engine, clock, lamps = await occupied()
    if choice is not None:
        await engine.handle(ROOM, choice)
    lamps.commands.clear()
    await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, online=False))
    await engine.handle(ROOM, LightAvailabilityEvent(TV, online=False))
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.unreachable_lights == {FLOOR, TV}
    clock.seconds = 5 * 3600
    await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, online=True))
    clock.seconds += 1
    await engine.handle(ROOM, LightAvailabilityEvent(TV, online=True))
    await engine.handle(ROOM, TickEvent())
    assert not lamps.commands
    payload = state_payload(
        engine.states[ROOM],
        policy=engine.policy(ROOM),
        zigbee_is_ready=True,
        observed=clock.local(),
        elapsed=clock.seconds,
    )
    assert payload["unreachable_lights"] == [] and payload["reconcile_at"]
    assert payload["reason"] == expected_reason
    clock.seconds += 1
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, LightAvailabilityEvent(TV, online=True))
    clock.seconds += 60
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands == [(ROOM, expected_command)]
    assert engine.states[ROOM].context.recovery is None


async def test_power_returns_to_empty_room_and_no_stale_override_masks_next_arrival() -> (
    None
):
    engine, clock, lamps = await occupied()
    await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, online=False))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=False))
    await engine.handle(ROOM, SensorReportEvent(TABLE, active=False))
    clock.seconds = 300
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].occupied is False
    await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, online=True))
    clock.seconds += 1
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-2:] == [(ROOM, TurnOff(8)), (ROOM, TurnOff())]
    await engine.handle(ROOM, ManualLightChangeEvent(on=False))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    assert lamps.commands[-1] == (ROOM, ApplyScene("abendrot", 0.2))


@pytest.mark.parametrize("off", [OffRequestedEvent(), ManualLightChangeEvent(on=False)])
async def test_ending_a_manual_light_in_an_empty_room_does_not_block_the_next_visit(
    off: OffRequestedEvent | ManualLightChangeEvent,
) -> None:
    engine, clock, lamps = await occupied()
    for sensor in (SOFA, TABLE):
        await engine.handle(ROOM, SensorReportEvent(sensor, active=False))
    clock.seconds = 300
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, ManualLightChangeEvent(on=True))
    await engine.handle(ROOM, TickEvent())
    assert (
        engine.states[ROOM].occupied is False and engine.states[ROOM].vacancy_deadline
    )
    await engine.handle(ROOM, off)
    assert not engine.states[ROOM].manual_override
    await engine.handle(ROOM, SensorReportEvent(DOOR, active=True))
    assert lamps.commands[-1] == (ROOM, ApplyScene("abendrot", 0.2))


async def test_failed_recall_after_power_returns_retries_the_chosen_scene() -> None:
    engine, clock, lamps = await occupied()
    await engine.handle(ROOM, SceneRequestedEvent("hell"))
    lamps.commands.clear()
    await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, online=False))
    await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, online=True))
    lamps.available = False
    clock.seconds = 1
    await engine.handle(ROOM, TickEvent())
    lamps.available = True
    clock.seconds = 6
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands == [(ROOM, ApplyScene("hell", 0.2))]
    assert (
        engine.states[ROOM].manual_override
        and engine.states[ROOM].applied_scene == "hell"
    )


def test_restore_needs_known_occupancy_and_respects_daylight() -> None:
    policy = HOME.policies()[ROOM]
    state = State(
        zigbee_bridge_online=True, online_sensors=frozenset(HOME.sensors_for(ROOM))
    )
    for online in (False, True):
        state, _ = decide(
            policy, state, LightAvailabilityEvent(TV, online=online), 1, time(12)
        )
    state, command = decide(policy, state, TickEvent(), 2, time(12))
    assert command is None and state.occupied is None
    window = HOME.rooms[ROOM].settings.sensors["fenster"].zigbee
    state, _ = decide(
        policy, state, SensorReportEvent(window, active=None, lux=200), 3, time(12)
    )
    state, _ = decide(policy, state, SensorReportEvent(SOFA, active=True), 4, time(12))
    assert decide(policy, state, TickEvent(), 5, time(12))[1] == TurnOff()


async def test_quick_second_disconnect_cancels_the_pending_room_write() -> None:
    engine, clock, lamps = await occupied()
    lamps.commands.clear()
    for online in (False, True, False):
        await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, online=online))
    clock.seconds = 5
    await engine.handle(ROOM, TickEvent())
    assert not lamps.commands
    await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, online=True))
    clock.seconds += 1
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands == [(ROOM, ApplyScene("abendrot", 0.2))]


async def test_manual_off_survives_zigbee_outage_and_missing_vacancy_reports() -> None:
    engine, clock, lamps = await occupied()
    await engine.handle(ROOM, ManualLightChangeEvent(on=False))
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(online=False))
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(online=True))
    for sensor in HOME.sensors_for(ROOM):
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, online=True))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=False))
    clock.seconds = 3600
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, SensorReportEvent(DOOR, active=True))
    assert engine.states[ROOM].manual_override and len(lamps.commands) == 1
    for sensor in (SOFA, TABLE):
        await engine.handle(ROOM, SensorReportEvent(sensor, active=False))
    clock.seconds += 300
    await engine.handle(ROOM, TickEvent())
    assert not engine.states[ROOM].manual_override
    await engine.handle(ROOM, SensorReportEvent(DOOR, active=True))
    assert lamps.commands == [(ROOM, ApplyScene("abendrot", 0.2))] * 2


async def test_a_manual_phase_leaves_every_lamp_alone_until_the_next_phase() -> None:
    plan = {f"rooms/{ROOM}/schedule/evening": "manual"}
    engine, clock, lamps = await occupied(example("ambient", plan))
    await engine.handle(ROOM, TickEvent())
    assert not lamps.commands
    assert reason(engine.policy(ROOM), engine.states[ROOM], 0) == "hands_off"
    await engine.handle(
        ROOM,
        ManualLightChangeEvent(on=True, light=FLOOR, properties=frozenset({"power"})),
    )
    for sensor in (SOFA, TABLE):
        await engine.handle(ROOM, SensorReportEvent(sensor, active=False))
    clock.seconds = 3600
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].occupied is False and not lamps.commands
    for online in (False, True):
        await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, online=online))
    clock.seconds += 5
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands == [(ROOM, RestoreManual(frozenset({FLOOR}), 0.2))]
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    assert len(lamps.commands) == 1
    clock.seconds = 5 * 3600
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("orientierung", 0.2))


async def test_requests_still_work_during_a_manual_phase() -> None:
    plan = {f"rooms/{ROOM}/schedule/evening": "manual"}
    engine, _, lamps = await occupied(example("ambient", plan))
    await engine.handle(ROOM, SceneRequestedEvent("hell"))
    await engine.handle(ROOM, OffRequestedEvent())
    assert lamps.commands == [(ROOM, ApplyScene("hell", 0.2)), (ROOM, TurnOff())]
    await engine.handle(ROOM, ModeEvent("movie"))
    await engine.handle(ROOM, ResumeAutomaticScenesEvent())
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("kino", 0.2))


async def test_an_off_phase_switches_the_lamps_off_while_somebody_stays() -> None:
    plan = {f"rooms/{ROOM}/schedule/night": "off"}
    engine, clock, lamps = await occupied(example("ambient", plan))
    clock.seconds = 5 * 3600
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands == [
        (ROOM, ApplyScene("abendrot", 0.2)),
        (ROOM, ApplyScene("off", 900)),
    ]


async def test_a_room_that_always_turns_on_ignores_daylight() -> None:
    config = example("ambient", {f"rooms/{ROOM}/turn_on_when": "always"})
    window = config.rooms[ROOM].settings.sensors["fenster"].zigbee
    policy = config.policies()[ROOM]
    state = State(
        zigbee_bridge_online=True, online_sensors=frozenset(config.sensors_for(ROOM))
    )
    state, _ = decide(
        policy, state, SensorReportEvent(window, active=None, lux=5000), 0, time(12)
    )
    command = decide(policy, state, SensorReportEvent(DOOR, active=True), 1, time(12))[
        1
    ]
    assert command == ApplyScene("hell")
