from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from circadia.adapters.journal import JsonLog
from circadia.application import Engine, LightUnavailable
from circadia.config import load
from circadia.domain import (
    ApplyScene,
    LightCommand,
    SceneRequestedEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    State,
    TickEvent,
    TurnOff,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.simulation import RecordingLights, VirtualClock


class Publisher:
    def __init__(self) -> None:
        self.states: list[State] = []

    async def publish(self, room: str, state: State) -> None:
        self.states.append(state)


class FaultyLights(RecordingLights):
    fail = False

    async def apply(self, room: str, command: LightCommand) -> None:
        if self.fail:
            raise LightUnavailable("bridge unavailable")
        await super().apply(room, command)


async def test_failed_scene_request_is_retried_once_the_lights_are_back() -> None:
    config = load(Path("config/circadia.yaml"))
    room = "hallway"
    policy = config.policies()[room]
    clock = VirtualClock(datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo("Europe/Berlin"))
    lights = FaultyLights()
    engine = Engine(
        policies={room: policy},
        clock=clock,
        lights=lights,
        publisher=Publisher(),
        journal=JsonLog(clock),
    )
    await engine.handle(room, ZigbeeBridgeAvailabilityEvent(online=True))
    for sensor in policy.sensors:
        await engine.handle(room, SensorAvailabilityEvent(sensor, online=True))
    lights.fail = True
    await engine.handle(room, SceneRequestedEvent("evening"))
    lights.fail = False
    for clock.seconds in (4, 5, 6, 30):
        await engine.handle(room, TickEvent())
    assert lights.commands == [(room, ApplyScene("evening"))]
    assert engine.states[room].applied_scene == "evening"


async def test_reload_drops_the_retry_of_a_changed_scene() -> None:
    config = load(Path("config/circadia.yaml"))
    room = "hallway"
    policy = config.policies()[room]
    clock = VirtualClock(datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo("Europe/Berlin"))
    lights = FaultyLights()
    engine = Engine(
        policies={room: policy},
        clock=clock,
        lights=lights,
        publisher=Publisher(),
        journal=JsonLog(clock),
    )
    await engine.handle(room, ZigbeeBridgeAvailabilityEvent(online=True))
    for sensor in policy.sensors:
        await engine.handle(room, SensorAvailabilityEvent(sensor, online=True))
    lights.fail = True
    await engine.handle(room, SceneRequestedEvent("evening"))
    lights.fail = False
    engine.update_policies({room: policy}, changed_scenes={"evening"})
    clock.seconds = 5
    await engine.handle(room, TickEvent())
    assert lights.commands == []


@pytest.mark.parametrize("sensor_stays_online", [True, False])
async def test_failed_writes_retry_while_sensor_is_online(sensor_stays_online: bool) -> None:
    config = load(Path("config/circadia.yaml"))
    room = "hallway"
    policy = config.policies()[room]
    sensor = next(iter(policy.sensors))
    clock = VirtualClock(datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo("Europe/Berlin"))
    publisher = Publisher()
    lights = FaultyLights()
    engine = Engine(
        policies={room: policy},
        clock=clock,
        lights=lights,
        publisher=publisher,
        journal=JsonLog(clock),
    )
    await engine.handle(room, ZigbeeBridgeAvailabilityEvent(online=True))
    await engine.handle(room, SensorAvailabilityEvent(sensor, online=True))
    assert not lights.commands
    lights.fail = True
    await engine.handle(room, SensorReportEvent(sensor, True, 40))
    assert publisher.states[-1].light_on is None
    lights.fail = False
    clock.seconds = 4
    await engine.handle(room, TickEvent())
    assert not lights.commands
    clock.seconds = 5
    await engine.handle(room, TickEvent())
    assert lights.commands == [(room, ApplyScene("day"))]
    lights.fail = True
    clock.seconds = 31
    await engine.handle(room, TickEvent())
    assert publisher.states[-1].vacancy_deadline is None
    assert publisher.states[-1].turn_off_retry_at == 36
    lights.fail = False
    clock.seconds = 35
    await engine.handle(room, TickEvent())
    assert lights.commands == [(room, ApplyScene("day"))]
    if not sensor_stays_online:
        await engine.handle(room, SensorAvailabilityEvent(sensor, online=False))
    clock.seconds = 36
    await engine.handle(room, TickEvent())
    assert publisher.states[-1].turn_off_retry_at is None
    expected = [(room, ApplyScene("day"))]
    if sensor_stays_online:
        assert publisher.states[-1].light_on is False
        assert lights.commands == [*expected, (room, TurnOff())]
    else:
        assert lights.commands == expected
