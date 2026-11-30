from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from circadia.adapters.common import JsonLog
from circadia.application import Engine, LightUnavailable
from circadia.config import load
from circadia.domain import Availability, Command, Report, State, Tick
from circadia.replay import SimulatedLights, VirtualClock


class Publisher:
    def __init__(self) -> None:
        self.states: list[State] = []

    async def publish(self, room: str, state: State) -> None:
        self.states.append(state)


class FaultyLights(SimulatedLights):
    fail = False

    async def apply(self, room: str, command: Command) -> None:
        if self.fail:
            raise LightUnavailable("bridge unavailable")
        await super().apply(room, command)


async def test_failed_write_is_retried_and_offline_cancels_pending_off() -> None:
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
        journal=JsonLog(),
    )
    await engine.handle(room, Availability(None, True))
    await engine.handle(room, Availability(sensor, True))
    assert not lights.commands
    lights.fail = True
    await engine.handle(room, Report(sensor, True, 40))
    assert publisher.states[-1].light_on is None
    lights.fail = False
    clock.seconds = 4
    await engine.handle(room, Tick())
    assert not lights.commands
    clock.seconds = 5
    await engine.handle(room, Tick())
    assert lights.commands == [(room, Command("day"))]
    lights.fail = True
    clock.seconds = 31
    await engine.handle(room, Tick())
    assert publisher.states[-1].off_at == 36
    await engine.handle(room, Availability(sensor, False))
    lights.fail = False
    clock.seconds = 60
    await engine.handle(room, Tick())
    assert lights.commands == [(room, Command("day"))]
