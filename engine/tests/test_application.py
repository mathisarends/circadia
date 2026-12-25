from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from homes import example

from circadia.adapters.journal import JsonLog
from circadia.adapters.offline import RecordingLights, VirtualClock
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

HALLWAY_MOTION = "0x0000000000000001"
STUDY_PRESENCE = "0x0000000000000002"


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
    config = load(Path("config/circadia.yml"))
    room = "hallway"
    policy = config.policies()[room]
    clock = VirtualClock(
        datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo("Europe/Berlin")
    )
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
    await engine.handle(room, SceneRequestedEvent("warm"))
    lights.fail = False
    for clock.seconds in (4, 5, 6, 30):
        await engine.handle(room, TickEvent())
    assert lights.commands == [(room, ApplyScene("warm"))]
    assert engine.states[room].applied_scene == "warm"


async def test_reload_drops_the_retry_of_a_changed_scene() -> None:
    config = load(Path("config/circadia.yml"))
    room = "hallway"
    policy = config.policies()[room]
    clock = VirtualClock(
        datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo("Europe/Berlin")
    )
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
    await engine.handle(room, SceneRequestedEvent("warm"))
    lights.fail = False
    engine.update_policies({room: policy}, changed_scenes={room: {"warm"}})
    clock.seconds = 5
    await engine.handle(room, TickEvent())
    assert lights.commands == []


@pytest.mark.parametrize(
    ("sensor_stays_online", "light_on", "commands"),
    [
        (True, False, [ApplyScene("bright"), TurnOff()]),
        (False, None, [ApplyScene("bright")]),
    ],
)
async def test_failed_writes_retry_while_sensor_is_online(
    sensor_stays_online: bool, light_on: bool | None, commands: list[LightCommand]
) -> None:
    config = load(Path("config/circadia.yml"))
    room = "hallway"
    policy = config.policies()[room]
    sensor = next(iter(policy.sensors))
    clock = VirtualClock(
        datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo("Europe/Berlin")
    )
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
    await engine.handle(room, SensorReportEvent(sensor, active=True, lux=40))
    assert publisher.states[-1].light_on is None
    lights.fail = False
    clock.seconds = 4
    await engine.handle(room, TickEvent())
    assert not lights.commands
    clock.seconds = 5
    await engine.handle(room, TickEvent())
    assert lights.commands == [(room, ApplyScene("bright"))]
    lights.fail = True
    clock.seconds = 31
    await engine.handle(room, TickEvent())
    assert publisher.states[-1].vacancy_deadline is None
    assert publisher.states[-1].turn_off_retry_at == 36
    lights.fail = False
    clock.seconds = 35
    await engine.handle(room, TickEvent())
    assert lights.commands == [(room, ApplyScene("bright"))]
    if not sensor_stays_online:
        await engine.handle(room, SensorAvailabilityEvent(sensor, online=False))
    clock.seconds = 36
    await engine.handle(room, TickEvent())
    assert publisher.states[-1].turn_off_retry_at is None
    assert publisher.states[-1].light_on is light_on
    assert lights.commands == [(room, command) for command in commands]


def hallway_engine() -> tuple[Engine, VirtualClock, FaultyLights]:
    clock = VirtualClock(
        datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo("Europe/Berlin")
    )
    lights = FaultyLights()
    config = load(Path("config/circadia.yml"))
    engine = Engine(config.policies(), clock, lights, Publisher(), JsonLog(clock))
    return engine, clock, lights


async def test_a_new_lamp_gets_the_scene_of_an_occupied_room() -> None:
    engine, clock, lights = hallway_engine()
    await engine.handle("hallway", ZigbeeBridgeAvailabilityEvent(online=True))
    await engine.handle("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=True))
    await engine.handle("hallway", SensorReportEvent(HALLWAY_MOTION, active=True))
    lit = example(
        "circadia",
        {
            "rooms/hallway/lamps/wall": {"hue": "Hallway wall"},
            "ids/hue_lamps/Hallway wall": "00000000-0000-4000-8000-000000000009",
        },
    )
    engine.update_policies(lit.policies(), changed_scenes={"hallway": {"bright"}})
    clock.seconds = 1
    await engine.handle("hallway", TickEvent())
    assert engine.states["hallway"].occupied is None
    await engine.handle("hallway", SensorReportEvent(HALLWAY_MOTION, active=True))
    await engine.handle("hallway", TickEvent())
    assert lights.commands == [("hallway", ApplyScene("bright"))] * 2
    restarted_vacancy_deadline = 31
    clock.seconds = restarted_vacancy_deadline
    await engine.handle("hallway", TickEvent())
    assert lights.commands[-1] == ("hallway", TurnOff())


async def test_a_light_still_goes_off_when_its_only_sensor_moves_away() -> None:
    engine, clock, lights = hallway_engine()
    await engine.handle("hallway", ZigbeeBridgeAvailabilityEvent(online=True))
    await engine.handle("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=True))
    await engine.handle(
        "hallway", SensorReportEvent(HALLWAY_MOTION, active=True, lux=20)
    )
    replacement = "0x0000000000000009"
    swapped = example(
        "circadia",
        {"rooms/hallway/sensors/door/zigbee": "spare", "ids/zigbee/spare": replacement},
    )
    engine.update_policies(swapped.policies(), changed_scenes={})
    clock.seconds = 5
    await engine.handle("hallway", SensorAvailabilityEvent(replacement, online=True))
    state = engine.states["hallway"]
    assert state.online_sensors == {replacement}
    assert state.occupied is None and state.light_on
    assert state.readings == {} and state.context.ambient is None
    await engine.handle("hallway", TickEvent())
    clock.seconds = 36
    await engine.handle("hallway", TickEvent())
    assert lights.commands[-1] == ("hallway", TurnOff())


@pytest.mark.parametrize(
    ("dark_below", "expected"), [(150, []), (250, [ApplyScene("bright")])]
)
async def test_a_new_light_level_applies_to_the_last_reading(
    dark_below: int, expected: list[LightCommand]
) -> None:
    engine, clock, lights = hallway_engine()
    await engine.handle("hallway", ZigbeeBridgeAvailabilityEvent(online=True))
    await engine.handle("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=True))
    await engine.handle(
        "hallway", SensorReportEvent(HALLWAY_MOTION, active=None, lux=200)
    )
    calibrated = example("circadia", {"rooms/hallway/dark_below_lux": dark_below})
    engine.update_policies(calibrated.policies(), changed_scenes={})
    clock.seconds = 5
    await engine.handle("hallway", SensorReportEvent(HALLWAY_MOTION, active=True))
    assert [command for _, command in lights.commands] == expected


async def test_rooms_come_and_go_without_disturbing_the_others() -> None:
    engine, _, lights = hallway_engine()
    await engine.handle("hallway", ZigbeeBridgeAvailabilityEvent(online=True))
    before = engine.states["hallway"]
    smaller = example("circadia", {"rooms/study": None, "rooms/kitchen": None})
    engine.update_policies(smaller.policies(), changed_scenes={})
    await engine.handle("study", ZigbeeBridgeAvailabilityEvent(online=True))
    await engine.broadcast(TickEvent())
    assert engine.states == {"hallway": before}
    engine.update_policies(
        load(Path("config/circadia.yml")).policies(), changed_scenes={}
    )
    assert engine.states["study"] == State()
    await engine.handle("study", ZigbeeBridgeAvailabilityEvent(online=True))
    await engine.handle("study", SensorAvailabilityEvent(STUDY_PRESENCE, online=True))
    await engine.handle("study", SensorReportEvent(STUDY_PRESENCE, active=True))
    assert lights.commands == [("study", ApplyScene("bright"))]


async def test_a_phase_change_takes_as_long_as_the_new_phase_says() -> None:
    entries = {
        "phases/evening": {"at": "18:30", "fade": "75m"},
        "rooms/flur/light": {"evening": {"brightness": 40, "warmth": 60}},
    }
    room = "flur"
    policy = example("ambient", entries).policies()[room]
    before_evening = datetime(2026, 1, 1, 17, 29, 50, tzinfo=UTC)
    clock = VirtualClock(before_evening, ZoneInfo("Europe/Berlin"))
    lights = RecordingLights()
    engine = Engine(
        policies={room: policy},
        clock=clock,
        lights=lights,
        publisher=Publisher(),
        journal=JsonLog(clock),
    )
    [sensor] = policy.sensors
    await engine.handle(room, ZigbeeBridgeAvailabilityEvent(online=True))
    await engine.handle(room, SensorAvailabilityEvent(sensor, online=True))
    await engine.handle(room, SensorReportEvent(sensor, active=True, lux=5))
    clock.seconds = 20
    await engine.handle(room, TickEvent())
    assert lights.commands == [
        (room, ApplyScene("hell")),
        (room, ApplyScene("light.evening", 75 * 60)),
    ]
