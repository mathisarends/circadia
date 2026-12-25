from datetime import UTC, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from homes import example

from circadia.adapters.journal import JsonLog
from circadia.adapters.offline import NoPublisher, RecordingLights, VirtualClock
from circadia.adapters.room_api import RequestDecoder
from circadia.application import Engine
from circadia.config import load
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

EXAMPLE = Path("config/ambient.yml")
ROOM = "wohnzimmer"


def test_a_room_extends_the_shared_schedule_and_can_skip_entries() -> None:
    schedule = {"21:00": "dim"}
    extended = example("circadia", {"rooms/study/schedule": schedule}).policies()[
        "study"
    ]
    assert [extended.scene_at(time(hour)) for hour in (12, 20, 21)] == [
        "bright",
        "warm",
        "dim",
    ]
    schedule = {"18:30": "skip", "21:00": "dim"}
    skipped = example("circadia", {"rooms/study/schedule": schedule}).policies()[
        "study"
    ]
    assert [skipped.scene_at(time(hour)) for hour in (12, 20, 21)] == [
        "bright",
        "bright",
        "dim",
    ]


async def prepared(room: str, clock: VirtualClock, lamps: RecordingLights) -> Engine:
    config = load(EXAMPLE)
    engine = Engine(config.policies(), clock, lamps, NoPublisher(), JsonLog(clock))
    await engine.handle(room, ZigbeeBridgeAvailabilityEvent(online=True))
    for sensor in config.sensors_for(room):
        await engine.handle(room, SensorAvailabilityEvent(sensor, online=True))
    return engine


@pytest.mark.parametrize("return_at", [31, 40])
async def test_lamp_lux_never_blocks_a_return_even_mid_fade(return_at: int) -> None:
    room = "flur"
    clock = VirtualClock(
        datetime(2026, 12, 12, 17, tzinfo=UTC), ZoneInfo("Europe/Berlin")
    )
    lamps = RecordingLights()
    engine = await prepared(room, clock, lamps)
    pir = "0x0000000000000005"
    await engine.handle(room, SensorReportEvent(pir, active=True, lux=8))
    clock.seconds = 5
    await engine.handle(room, SensorReportEvent(pir, active=None, lux=310))
    clock.seconds = 30
    await engine.handle(room, TickEvent())
    assert engine.states[room].context.fading_until == 33
    clock.seconds = return_at
    await engine.handle(room, SensorReportEvent(pir, active=True))
    assert engine.states[room].context.fading_until is None
    assert lamps.commands == [
        (room, ApplyScene("warm", 0)),
        (room, TurnOff(3)),
        (room, ApplyScene("warm", 0)),
    ]


async def test_mode_manual_and_solar_phase_have_distinct_priorities() -> None:
    clock = VirtualClock(
        datetime(2026, 12, 12, 13, tzinfo=UTC), ZoneInfo("Europe/Berlin")
    )
    lamps = RecordingLights()
    engine = await prepared(ROOM, clock, lamps)
    await engine.handle(ROOM, SensorReportEvent("0x0000000000000002", active=True))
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
    assert requests.decode(topic, start, retained=True) == []
    assert requests.decode(topic, b'{"action":"mode","mode":null}') == [
        (ROOM, ModeEvent(None))
    ]
    with pytest.raises(ValueError, match="Unknown mode"):
        requests.decode("circadia/rooms/flur/intent", start)
    with pytest.raises(ValueError, match="Unknown scene"):
        requests.decode(
            "circadia/rooms/flur/intent", b'{"action":"scene","scene":"kino"}'
        )


@pytest.mark.parametrize(
    ("lux", "age", "expected"), [(105, 0, True), (115, 0, False), (300, 301, True)]
)
def test_daylight_source_hysteresis_and_age(
    lux: float, age: float, expected: bool
) -> None:
    config = load(EXAMPLE)
    policy = config.policies()[ROOM]
    state = State(
        zigbee_bridge_online=True, online_sensors=frozenset(config.sensors_for(ROOM))
    )
    window = "0x0000000000000004"
    door = "0x0000000000000001"
    state, _ = decide(
        policy, state, SensorReportEvent(window, active=None, lux=90), 0, time(12)
    )
    state, _ = decide(
        policy, state, SensorReportEvent(window, active=None, lux=lux), 1, time(12)
    )
    state, cmd = decide(
        policy, state, SensorReportEvent(door, active=True, lux=800), 1 + age, time(12)
    )
    assert state.lux == lux
    assert cmd == (ApplyScene("hell") if expected else None)


def test_missing_or_stale_light_reading_allows_entry() -> None:
    config = load(EXAMPLE)
    policy = config.policies()[ROOM]
    state = State(
        zigbee_bridge_online=True, online_sensors=frozenset(config.sensors_for(ROOM))
    )
    old = SensorReportEvent(
        "0x0000000000000004", active=None, lux=600, lux_age_seconds=400
    )
    state, _ = decide(policy, state, old, 0, time(12))
    event = SensorReportEvent("0x0000000000000001", active=True)
    assert decide(policy, state, event, 1, time(12))[1] == ApplyScene("hell")
