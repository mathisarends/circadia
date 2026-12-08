import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from z2mify import Z2M
from z2mify.testing import FakeZ2M, binary, numeric

from circadia.adapters.zigbee import ZigbeeSensors, follow_zigbee
from circadia.config import load
from circadia.domain import (
    Event,
    SensorAvailabilityEvent,
    SensorReportEvent,
    ZigbeeBridgeAvailabilityEvent,
)

CONFIG = load(Path("config/circadia.yaml"))
ROOMS = list(CONFIG.rooms)
PIR = "0x0000000000000001"  # The hallway's motion sensor reports `occupancy`.
DESK = "0x0000000000000002"  # The study's presence sensor reports `presence`.
ONLINE = b'{"state":"online"}'


class Rooms:
    """Collect the room events and journal records of the adapter."""

    def __init__(self) -> None:
        self.deliveries: list[tuple[str, Event]] = []
        self.notes: list[tuple[str, str]] = []
        self._changed = asyncio.Event()

    def deliver(self, room: str, event: Event) -> None:
        self.deliveries.append((room, event))
        self._changed.set()

    def record(self, kind: str, room: str, **_fields: object) -> None:
        self.notes.append((kind, room))
        self._changed.set()

    def reports(self) -> list[tuple[str, Event]]:
        return [delivery for delivery in self.deliveries if _is_report(delivery)]

    async def until(self, done: Callable[[], bool]) -> None:
        while not done():
            self._changed.clear()
            await self._changed.wait()


@pytest.fixture
def fake() -> FakeZ2M:
    fake = FakeZ2M()
    fake.add_device(
        "pir",
        ieee=PIR,
        exposes=[binary("occupancy"), numeric("illuminance"), numeric("battery")],
    )
    fake.add_device("desk", ieee=DESK, exposes=[numeric("illuminance"), binary("presence")])
    for name in ("pir", "desk"):
        fake.publish(f"zigbee2mqtt/{name}/availability", ONLINE, retain=True)
    return fake


@asynccontextmanager
async def connected(fake: FakeZ2M, rooms: Rooms) -> AsyncGenerator[Z2M]:
    z2m = fake.client()
    sensors = ZigbeeSensors(CONFIG, rooms.deliver, rooms, z2m)
    z2m.on(None, sensors.handle)
    async with asyncio.timeout(5), z2m:
        yield z2m


def bridge(*, online: bool) -> list[tuple[str, Event]]:
    return [(room, ZigbeeBridgeAvailabilityEvent(online)) for room in ROOMS]


async def test_connecting_reports_the_bridge_and_online_sensors(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        pass
    assert rooms.deliveries == [
        *bridge(online=True),
        ("hallway", SensorAvailabilityEvent(PIR, True)),
        ("study", SensorAvailabilityEvent(DESK, True)),
    ]
    assert rooms.notes == []


async def test_each_message_reports_once_with_its_light_level(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        await fake.report("pir", {"occupancy": True, "illuminance": 60, "battery": 83})
        fake.publish("zigbee2mqtt/pir", b'{"illuminance":70,"linkquality":90}')
        fake.publish("zigbee2mqtt/pir", b'{"linkquality":80}')
        await fake.settle()
        await fake.report("desk", {"presence": True, "illuminance": 12})
    assert rooms.reports() == [
        ("hallway", SensorReportEvent(PIR, True, 60, 83)),
        ("hallway", SensorReportEvent(PIR, None, 70)),
        ("study", SensorReportEvent(DESK, True, 12)),
    ]


async def test_a_reconnect_forgets_sensors_and_skips_retained_readings(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        await fake.report("pir", {"occupancy": True}, retain=True)
        rooms.deliveries.clear()
        await fake.drop_connections()
        await rooms.until(lambda: len(rooms.deliveries) == 2 * len(ROOMS) + 2)
        await fake.settle()
    assert rooms.deliveries == [
        *bridge(online=False),
        *bridge(online=True),
        ("study", SensorAvailabilityEvent(DESK, True)),
        ("hallway", SensorAvailabilityEvent(PIR, True)),
    ]
    assert rooms.notes == [("zigbee_disconnected", ""), ("zigbee_reconnected", "")]


async def test_the_sensors_return_with_the_bridge(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        rooms.deliveries.clear()
        await fake.set_bridge_state(online=False)
        await fake.set_bridge_state(online=True)
    assert rooms.deliveries == [
        *bridge(online=False),
        *bridge(online=True),
        ("study", SensorAvailabilityEvent(DESK, True)),
        ("hallway", SensorAvailabilityEvent(PIR, True)),
    ]


async def test_a_renamed_sensor_reports_until_it_is_removed(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        rooms.deliveries.clear()
        fake.rename_device("pir", "hall/pir")
        await fake.settle()
        await fake.report("hall/pir", {"occupancy": True})
        fake.remove_device("hall/pir")
        await fake.settle()
    assert rooms.deliveries == [
        ("hallway", SensorReportEvent(PIR, True)),
        ("hallway", SensorAvailabilityEvent(PIR, False)),
    ]


@pytest.mark.parametrize(
    ("payload", "noted"),
    [
        (b'{"occupancy":"false"}', True),
        (b'{"occupancy":null}', True),
        (b'{"illuminance":-1}', True),
        (b'{"battery":101}', True),
        # z2mify drops these before they reach Circadia.
        (b'{"illuminance":NaN}', False),
        (b"[]", False),
        (b"not json", False),
    ],
)
async def test_invalid_readings_are_skipped(fake: FakeZ2M, payload: bytes, noted: bool) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        fake.publish("zigbee2mqtt/pir", payload)
        await fake.settle()
    assert rooms.reports() == []
    assert rooms.notes == ([("invalid_payload", "hallway")] if noted else [])


async def test_follow_retries_until_the_first_connection_succeeds(fake: FakeZ2M) -> None:
    fake.online = False
    rooms = Rooms()
    task = asyncio.create_task(follow_zigbee(CONFIG, fake, rooms.deliver, rooms))
    try:
        async with asyncio.timeout(5):
            await rooms.until(lambda: bool(rooms.notes))
            fake.online = True
            online = ("hallway", SensorAvailabilityEvent(PIR, True))
            await rooms.until(lambda: online in rooms.deliveries)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert rooms.notes == [("zigbee_disconnected", "")]
    assert rooms.deliveries[: 2 * len(ROOMS)] == [*bridge(online=False), *bridge(online=True)]


def _is_report(delivery: tuple[str, Event]) -> bool:
    return isinstance(delivery[1], SensorReportEvent)
