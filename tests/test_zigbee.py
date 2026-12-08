import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest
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

    async def until(self, done: Callable[[], bool]) -> None:
        while not done():
            self._changed.clear()
            await self._changed.wait()

    def reports(self) -> list[tuple[str, Event]]:
        return [delivery for delivery in self.deliveries if _is_report(delivery)]


@pytest.fixture
def fake() -> FakeZ2M:
    fake = FakeZ2M()
    fake.add_device(
        "pir",
        ieee=PIR,
        exposes=[binary("occupancy"), numeric("illuminance"), numeric("battery")],
    )
    # The typed illuminance comes before the raw presence feature in z2mify's events.
    fake.add_device("desk", ieee=DESK, exposes=[numeric("illuminance"), binary("presence")])
    for topic in ("bridge/state", "pir/availability", "desk/availability"):
        fake.publish(f"zigbee2mqtt/{topic}", ONLINE, retain=True)
    return fake


def sensors(fake: FakeZ2M, rooms: Rooms) -> ZigbeeSensors:
    return ZigbeeSensors(
        CONFIG, rooms.deliver, rooms, transport=fake, reconnect_backoff_seconds=(0.01, 0.05)
    )


def bridge(*, online: bool) -> list[tuple[str, Event]]:
    return [(room, ZigbeeBridgeAvailabilityEvent(online)) for room in ROOMS]


async def test_connecting_reports_the_bridge_and_online_sensors(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with asyncio.timeout(5), sensors(fake, rooms):
        pass
    assert rooms.deliveries == [
        *bridge(online=True),
        ("hallway", SensorAvailabilityEvent(PIR, True)),
        ("study", SensorAvailabilityEvent(DESK, True)),
    ]
    assert rooms.notes == []


async def test_each_message_reports_once_with_its_light_level(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with asyncio.timeout(5), sensors(fake, rooms):
        await fake.report("pir", {"occupancy": True, "illuminance": 60, "battery": 83})
        fake.publish("zigbee2mqtt/pir", b'{"illuminance":70}')
        await fake.settle()
        await fake.report("desk", {"presence": True, "illuminance": 12})
    assert rooms.reports() == [
        ("hallway", SensorReportEvent(PIR, True, 60, 83)),
        ("hallway", SensorReportEvent(PIR, None, 70)),
        ("study", SensorReportEvent(DESK, True, 12)),
    ]


async def test_a_reconnect_forgets_sensors_and_skips_retained_readings(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with asyncio.timeout(5), sensors(fake, rooms):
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


async def test_a_renamed_sensor_reports_until_it_is_removed(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with asyncio.timeout(5), sensors(fake, rooms):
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
    async with asyncio.timeout(5), sensors(fake, rooms):
        fake.publish("zigbee2mqtt/pir", payload)
        await fake.settle()
    assert rooms.reports() == []
    assert rooms.notes == ([("invalid_payload", "hallway")] if noted else [])


@pytest.mark.parametrize("data", [b"{}", b'"online"', b'{"state":"unknown"}'])
async def test_an_unknown_bridge_state_is_noted(data: bytes) -> None:
    fake = FakeZ2M()
    fake.publish("zigbee2mqtt/bridge/state", data, retain=True)
    rooms = Rooms()
    async with asyncio.timeout(5), sensors(fake, rooms):
        pass
    assert rooms.deliveries == []
    assert rooms.notes == [("invalid_payload", "")]


async def test_a_sensor_without_its_field_is_noted() -> None:
    fake = FakeZ2M()
    fake.add_device("desk", ieee=DESK, exposes=[binary("occupancy")])
    rooms = Rooms()
    async with asyncio.timeout(5), sensors(fake, rooms):
        pass
    assert rooms.notes == [("sensor_field_missing", "study")]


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
