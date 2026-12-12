from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from circadia.adapters.journal import JsonLog
from circadia.adapters.room_api import RequestDecoder
from circadia.application import Engine
from circadia.config import load
from circadia.domain import (
    ApplyScene,
    ManualLightChangeEvent,
    ModeEvent,
    OffRequestedEvent,
    ResumeAutomaticScenesEvent,
    SceneRequestedEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    TurnOff,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.simulation import NoPublisher, RecordingLights, VirtualClock

ROOM = "wohnzimmer"
HOME = load(Path("config/ambient.yaml"))
SOFA = HOME.devices["sofa"].ieee
TABLE = HOME.devices["esstisch"].ieee
DOOR = HOME.devices["eingang"].ieee


async def occupied() -> tuple[Engine, VirtualClock, RecordingLights]:
    clock = VirtualClock(datetime(2026, 12, 12, 18, tzinfo=UTC), ZoneInfo(HOME.timezone))
    lamps = RecordingLights()
    engine = Engine(HOME.policies(), clock, lamps, NoPublisher(), JsonLog(clock))
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(True))
    for sensor in HOME.sensors_for(ROOM):
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, True))
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    return engine, clock, lamps


async def test_manual_brightness_and_smart_off_survive_activity_until_everyone_leaves() -> None:
    engine, clock, lamps = await occupied()
    await engine.handle(ROOM, ManualLightChangeEvent())
    clock.seconds = 5 * 3600
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, SensorReportEvent(DOOR, True))
    assert engine.states[ROOM].light_on and engine.states[ROOM].manual_override
    await engine.handle(ROOM, ManualLightChangeEvent(False))
    await engine.handle(ROOM, ManualLightChangeEvent())
    await engine.handle(ROOM, ModeEvent("movie"))
    await engine.handle(ROOM, SensorReportEvent(TABLE, True))
    await engine.handle(ROOM, SensorReportEvent(SOFA, False))
    clock.seconds += 300
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].vacancy_deadline is None
    await engine.handle(ROOM, SensorReportEvent(TABLE, False))
    clock.seconds += 299
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].manual_override
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    await engine.handle(ROOM, SensorReportEvent(SOFA, False))
    clock.seconds += 300
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].occupied is False and not engine.states[ROOM].manual_override
    assert lamps.commands == [(ROOM, ApplyScene("abendrot", 0.2))]
    await engine.handle(ROOM, SensorReportEvent(DOOR, True))
    assert lamps.commands[-1] == (ROOM, ApplyScene("kino", 0.2))


async def test_mqtt_off_can_be_reversed_by_a_new_manual_choice_or_explicit_resume() -> None:
    engine, _, lamps = await occupied()
    topic = f"circadia/rooms/{ROOM}/intent"
    requests = RequestDecoder(HOME)
    assert requests.decode(topic, b'{"action":"off"}', retained=True) == []
    with pytest.raises(ValueError):
        requests.decode(topic, b'{"action":"off","scene":"hell"}')
    for room, event in requests.decode(topic, b'{"action":"off"}'):
        await engine.handle(room, event)
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    assert lamps.commands[-1] == (ROOM, TurnOff())
    await engine.handle(ROOM, ManualLightChangeEvent(True))
    assert engine.states[ROOM].light_on and engine.states[ROOM].manual_override
    await engine.handle(ROOM, SceneRequestedEvent("hell"))
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("hell", 0.2))
    await engine.handle(ROOM, ResumeAutomaticScenesEvent())
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("abendrot", 0.2))


async def test_mqtt_off_failure_retries_without_ending_the_visit() -> None:
    engine, clock, lamps = await occupied()
    lamps.available = False
    await engine.handle(ROOM, OffRequestedEvent())
    await engine.handle(ROOM, SensorReportEvent(DOOR, True))
    clock.seconds = 5
    lamps.available = True
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, TurnOff())
    assert engine.states[ROOM].manual_override and engine.states[ROOM].occupied
    await engine.handle(ROOM, ResumeAutomaticScenesEvent())
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("abendrot", 0.2))


@pytest.mark.parametrize("off", [OffRequestedEvent(), ManualLightChangeEvent(False)])
async def test_ending_a_manual_light_in_an_empty_room_does_not_block_the_next_visit(
    off: OffRequestedEvent | ManualLightChangeEvent,
) -> None:
    engine, clock, lamps = await occupied()
    for sensor in (SOFA, TABLE):
        await engine.handle(ROOM, SensorReportEvent(sensor, False))
    clock.seconds = 300
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, ManualLightChangeEvent(True))
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].occupied is False and engine.states[ROOM].vacancy_deadline
    await engine.handle(ROOM, off)
    assert not engine.states[ROOM].manual_override
    await engine.handle(ROOM, SensorReportEvent(DOOR, True))
    assert lamps.commands[-1] == (ROOM, ApplyScene("abendrot", 0.2))


async def test_manual_off_survives_zigbee_outage_and_missing_vacancy_reports() -> None:
    engine, clock, lamps = await occupied()
    await engine.handle(ROOM, ManualLightChangeEvent(False))
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(False))
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(True))
    for sensor in HOME.sensors_for(ROOM):
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, True))
    await engine.handle(ROOM, SensorReportEvent(SOFA, False))
    clock.seconds = 3600
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, SensorReportEvent(DOOR, True))
    assert engine.states[ROOM].manual_override and len(lamps.commands) == 1
    for sensor in (SOFA, TABLE):
        await engine.handle(ROOM, SensorReportEvent(sensor, False))
    clock.seconds += 300
    await engine.handle(ROOM, TickEvent())
    assert not engine.states[ROOM].manual_override
    await engine.handle(ROOM, SensorReportEvent(DOOR, True))
    assert lamps.commands == [(ROOM, ApplyScene("abendrot", 0.2))] * 2
