from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from circadia.adapters.journal import JsonLog
from circadia.adapters.room_api import RequestDecoder
from circadia.application import Engine
from circadia.config import Config, load, parse_config
from circadia.domain import (
    ApplyScene,
    ManualLightChangeEvent,
    ModeEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    State,
    TickEvent,
    TurnOff,
    ZigbeeBridgeAvailabilityEvent,
    decide,
)
from circadia.simulation import NoPublisher, RecordingLights, VirtualClock

EXAMPLE = Path("config/ambient.yaml")
ROOM = "wohnzimmer"
DAY = date(2026, 12, 12)


def test_one_room_entry_extends_the_shared_schedule_unless_replaced() -> None:
    data = load(Path("config/circadia.yaml")).model_dump()
    room = data["rooms"]["study"]
    room["schedule"] = {"21:00": "night"}
    extended = Config.model_validate(data)
    policy = extended.policies()["study"]
    assert policy.scene_at(time(12)) == "day"
    assert policy.scene_at(time(21)) == "night"
    room["replace_schedule"] = True
    replaced = Config.model_validate(data)
    assert replaced.policies()["study"].scene_at(time(12)) == "night"


def test_named_phases_follow_local_sunset_and_room_times() -> None:
    config = load(EXAMPLE)
    living = config.policies()[ROOM]
    winter = living.schedule_on(DAY)
    summer = living.schedule_on(date(2026, 6, 21))
    assert winter[0] == (time(6, 30), "hell")
    assert winter[1][1] == "abendrot"
    assert winter[1][0] < time(17) < summer[1][0]
    assert living.scene_at(datetime(2026, 12, 12, 2)) == "orientierung"
    assert living.scene_at(datetime(2026, 12, 12, 22)) == "abendrot"
    assert config.policies()["flur"].scene_at(datetime(2026, 12, 12, 22)) == "orientierung"


def test_tuning_is_reloadable_but_changed_hardware_needs_a_restart() -> None:
    source = EXAMPLE.read_text(encoding="utf-8")
    current = parse_config(source)
    tuning = source.replace("5m", "7m").replace("100", "110").replace("200ms", "100ms")
    assert current.can_reload_plan_from(parse_config(tuning))
    changed = source.replace("0x0000000000000001", "0x0000000000000011")
    assert not current.can_reload_plan_from(parse_config(changed))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("[eingang]", "[missing]"),
        ("[sofa, esstisch]", "[sofa, eingang]"),
        ("light: flurlicht", "light: stehlampe"),
        ("movie: kino", "movie: fehlt"),
        ("day: hell", "day: kino"),
        ("brightness: 35", "brightness: true"),
        ("phase_change: 15m", "phase_change: -1s"),
        ("vacant_after: 5m", "vacant_after: 0s"),
        ('"22:00": orientierung', '"22:00": hell\n      "22:00:00": warm'),
        ("location: {latitude: 52.52, longitude: 13.405}", ""),
        ("tv_licht: {brightness: 20", "tv_licht: {kelvin: 3000, brightness: 20"),
    ],
)
def test_bad_plan_fails_before_reload(old: str, new: str) -> None:
    original = EXAMPLE.read_text(encoding="utf-8")
    assert old in original
    with pytest.raises(ValueError):
        parse_config(original.replace(old, new))


async def prepared(room: str, clock: VirtualClock, lamps: RecordingLights) -> Engine:
    config = load(EXAMPLE)
    engine = Engine(config.policies(), clock, lamps, NoPublisher(), JsonLog(clock))
    await engine.handle(room, ZigbeeBridgeAvailabilityEvent(True))
    for sensor in config.sensors_for(room):
        await engine.handle(room, SensorAvailabilityEvent(sensor, True))
    return engine


@pytest.mark.parametrize("return_at", [31, 40])
async def test_lamp_lux_never_blocks_a_return_even_mid_fade(return_at: int) -> None:
    room = "flur"
    clock = VirtualClock(datetime(2026, 12, 12, 17, tzinfo=UTC), ZoneInfo("Europe/Berlin"))
    lamps = RecordingLights()
    engine = await prepared(room, clock, lamps)
    pir = "0x0000000000000005"
    await engine.handle(room, SensorReportEvent(pir, True, 8))
    clock.seconds = 5
    await engine.handle(room, SensorReportEvent(pir, None, 310))
    clock.seconds = 30
    await engine.handle(room, TickEvent())
    assert engine.states[room].context.fading_until == 33
    clock.seconds = return_at
    await engine.handle(room, SensorReportEvent(pir, True))
    assert engine.states[room].context.fading_until is None
    assert lamps.commands == [
        (room, ApplyScene("warm", 0.2)),
        (room, TurnOff(3)),
        (room, ApplyScene("warm", 0.2)),
    ]


async def test_mode_manual_and_solar_phase_have_distinct_priorities() -> None:
    clock = VirtualClock(datetime(2026, 12, 12, 13, tzinfo=UTC), ZoneInfo("Europe/Berlin"))
    lamps = RecordingLights()
    engine = await prepared(ROOM, clock, lamps)
    await engine.handle(ROOM, SensorReportEvent("0x0000000000000002", True))
    clock.seconds = 7200
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, ModeEvent("movie"))
    await engine.handle(ROOM, ManualLightChangeEvent(on=False))
    await engine.handle(ROOM, ModeEvent(None))
    assert engine.states[ROOM].manual_override
    assert lamps.commands == [
        (ROOM, ApplyScene("hell", 0.2)),
        (ROOM, ApplyScene("abendrot", 900)),
        (ROOM, ApplyScene("kino", 0.2)),
    ]


def test_room_mode_intents_are_scoped_and_reversible() -> None:
    config = load(EXAMPLE)
    requests = RequestDecoder(config)
    topic = "circadia/rooms/wohnzimmer/intent"
    start = b'{"action":"mode","mode":"movie"}'
    assert requests.decode(topic, start) == [(ROOM, ModeEvent("movie"))]
    assert requests.decode(topic, start, True) == []
    assert requests.decode(topic, b'{"action":"mode","mode":null}') == [(ROOM, ModeEvent(None))]
    with pytest.raises(ValueError, match="Unknown mode"):
        requests.decode("circadia/rooms/flur/intent", start)
    with pytest.raises(ValueError, match="Unknown scene"):
        requests.decode("circadia/rooms/flur/intent", b'{"action":"scene","scene":"kino"}')


@pytest.mark.parametrize(
    ("lux", "age", "expected"), [(105, 0, True), (115, 0, False), (300, 301, True)]
)
def test_daylight_source_hysteresis_and_age(lux: float, age: float, expected: bool) -> None:
    config = load(EXAMPLE)
    policy = config.policies()[ROOM]
    state = State(zigbee_bridge_online=True, online_sensors=frozenset(config.sensors_for(ROOM)))
    window = "0x0000000000000004"
    door = "0x0000000000000001"
    state, _ = decide(policy, state, SensorReportEvent(window, None, 90), 0, time(12))
    state, _ = decide(policy, state, SensorReportEvent(window, None, lux), 1, time(12))
    state, cmd = decide(policy, state, SensorReportEvent(door, True, 800), 1 + age, time(12))
    assert state.lux == lux
    assert cmd == (ApplyScene("hell") if expected else None)


def test_missing_or_stale_light_reading_allows_entry() -> None:
    config = load(EXAMPLE)
    policy = config.policies()[ROOM]
    state = State(zigbee_bridge_online=True, online_sensors=frozenset(config.sensors_for(ROOM)))
    old = SensorReportEvent("0x0000000000000004", None, 600, lux_age_seconds=400)
    state, _ = decide(policy, state, old, 0, time(12))
    event = SensorReportEvent("0x0000000000000001", True)
    assert decide(policy, state, event, 1, time(12))[1] == ApplyScene("hell")
