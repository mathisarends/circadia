import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from circadia.adapters.journal import JsonLog
from circadia.application import Engine, RoomInbox
from circadia.config import load
from circadia.domain import (
    ApplyScene,
    LightCommand,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TurnOff,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.simulation import NoPublisher, RecordingLights, VirtualClock

CONFIG = load(Path("config/circadia.yaml"))


class SlowLights(RecordingLights):
    """Hold back every write to the rooms in `blocked` until `release` is set."""

    def __init__(self, blocked: set[str]) -> None:
        super().__init__()
        self.blocked = blocked
        self.waiting = asyncio.Event()
        self.release = asyncio.Event()

    async def apply(self, room: str, command: LightCommand) -> None:
        if room in self.blocked:
            self.waiting.set()
            await self.release.wait()
        await super().apply(room, command)


@asynccontextmanager
async def running_inbox(lights: SlowLights, clock: VirtualClock) -> AsyncGenerator[RoomInbox]:
    engine = Engine(
        policies=CONFIG.policies(),
        clock=clock,
        lights=lights,
        publisher=NoPublisher(),
        journal=JsonLog(clock),
    )
    inbox = RoomInbox(engine)
    task = asyncio.create_task(inbox.run())
    try:
        inbox.put_all(ZigbeeBridgeAvailabilityEvent(online=True))
        for room, policy in CONFIG.policies().items():
            for sensor in policy.sensors:
                inbox.put(room, SensorAvailabilityEvent(sensor, online=True))
        yield inbox
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def virtual_clock() -> VirtualClock:
    return VirtualClock(datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo(CONFIG.timezone))


def motion(room: str) -> SensorReportEvent:
    return SensorReportEvent(next(iter(CONFIG.rooms[room].sensors)), active=True)


async def settle() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


async def test_slow_write_in_one_room_does_not_delay_another() -> None:
    lights = SlowLights(blocked={"hallway"})
    async with running_inbox(lights, virtual_clock()) as inbox:
        inbox.put("hallway", motion("hallway"))
        async with asyncio.timeout(2):
            await lights.waiting.wait()
        inbox.put("kitchen", motion("kitchen"))
        await settle()
        assert lights.commands == [("kitchen", ApplyScene("day"))]


async def test_movement_during_a_slow_write_is_handled_before_the_deadline() -> None:
    lights = SlowLights(blocked={"hallway"})
    clock = virtual_clock()
    async with running_inbox(lights, clock) as inbox:
        inbox.put("hallway", motion("hallway"))
        async with asyncio.timeout(2):
            await lights.waiting.wait()
        # The vacancy deadline passes while the write is stuck, and then someone moves.
        clock.seconds = 60
        inbox.tick()
        inbox.put("hallway", motion("hallway"))
        lights.release.set()
        await settle()
        inbox.tick()
        await settle()
        assert lights.commands == [("hallway", ApplyScene("day"))]


async def test_reports_between_ticks_still_allow_vacancy_to_expire() -> None:
    lights = SlowLights(blocked=set())
    clock = virtual_clock()
    async with running_inbox(lights, clock) as inbox:
        movement = motion("hallway")
        inbox.put("hallway", movement)
        await settle()
        for clock.seconds in (10, 20, 30):
            inbox.put("hallway", SensorReportEvent(movement.sensor, active=None, lux=5))
            inbox.tick()
            await settle()
        assert lights.commands == [("hallway", ApplyScene("day")), ("hallway", TurnOff())]
