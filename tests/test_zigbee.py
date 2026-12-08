import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from z2mify import Z2M, Resynced
from z2mify.testing import FakeZ2M, binary, numeric

from circadia.adapters.zigbee import TickingTransport, ZigbeeSensors, follow_zigbee
from circadia.config import Config, Sensor, load
from circadia.domain import (
    Event,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    ZigbeeBridgeAvailabilityEvent,
)

CONFIG = load(Path("config/circadia.yaml"))
ROOMS = list(CONFIG.rooms)
PIR = "0x0000000000000001"  # The hallway's motion sensor reports `occupancy`.
DESK = "0x0000000000000002"  # The study's presence sensor reports `presence`.
KITCHEN = "0x0000000000000004"  # The kitchen's presence sensor.
ONLINE = b'{"state":"online"}'
TICK = ("", TickEvent())


class Rooms:
    """Collect the room events and journal records of the adapter."""

    def __init__(self) -> None:
        self.deliveries: list[tuple[str, Event]] = []
        self.notes: list[tuple[str, str]] = []
        self.errors: list[object] = []
        self._changed = asyncio.Event()

    def deliver(self, room: str, event: Event) -> None:
        self.deliveries.append((room, event))
        self._changed.set()

    def tick(self) -> None:
        self.deliver(*TICK)

    def ticks(self) -> int:
        return self.deliveries.count(TICK)

    def record(self, kind: str, room: str, **fields: object) -> None:
        self.notes.append((kind, room))
        if "error" in fields:
            self.errors.append(fields["error"])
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
async def connected(
    fake: FakeZ2M,
    rooms: Rooms,
    *,
    config: Config = CONFIG,
    transport: TickingTransport | None = None,
) -> AsyncGenerator[Z2M]:
    z2m = fake.client() if transport is None else Z2M(transport=transport)
    sensors = ZigbeeSensors(config, rooms.deliver, rooms, z2m)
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


async def test_a_sensor_without_its_reading_is_noted(fake: FakeZ2M) -> None:
    fake.add_device("kitchen", ieee=KITCHEN, exposes=[numeric("illuminance")])
    fake.add_device("plug", exposes=[numeric("power")])  # Not configured as a sensor.
    rooms = Rooms()
    async with connected(fake, rooms):
        await fake.report("kitchen", {"presence": True, "illuminance": 5})
    assert rooms.notes == [("sensor_without_capability", "kitchen")]
    assert rooms.reports() == [("kitchen", SensorReportEvent(KITCHEN, None, 5))]


async def test_configured_keys_replace_the_devices_readings(fake: FakeZ2M) -> None:
    sensor = Sensor(role="motion", field="moving", lux_field="lux", battery_field="charge")
    hallway = CONFIG.rooms["hallway"].model_copy(update={"sensors": {PIR: sensor}})
    config = CONFIG.model_copy(update={"rooms": {**CONFIG.rooms, "hallway": hallway}})
    rooms = Rooms()
    async with connected(fake, rooms, config=config):
        await fake.report("pir", {"occupancy": False, "moving": True, "lux": 3, "charge": 50})
        fake.publish("zigbee2mqtt/pir", b'{"occupancy":true,"illuminance":9,"battery":40}')
        await fake.settle()
    assert rooms.reports() == [("hallway", SensorReportEvent(PIR, True, 3, 50))]
    assert rooms.notes == []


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
    assert rooms.errors == ["FakeZ2M dropped the connection"]


async def test_after_a_reconnect_the_sensors_count_once_the_broker_has_resynced(
    fake: FakeZ2M,
) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        rooms.deliveries.clear()
        fake.online = False
        await fake.drop_connections()
        await fake.set_availability("pir", online=False)
        fake.online = True
        await rooms.until(lambda: len(rooms.deliveries) == 2 * len(ROOMS) + 2)
        await fake.settle()
    # The pir was online before the outage; the replayed availability arrives first.
    assert rooms.deliveries == [
        *bridge(online=False),
        ("hallway", SensorAvailabilityEvent(PIR, False)),
        *bridge(online=True),
        ("study", SensorAvailabilityEvent(DESK, True)),
    ]


async def test_a_bridge_that_stopped_during_the_outage_stays_offline(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with connected(fake, rooms) as z2m:
        resynced = z2m.events(Resynced)
        rooms.deliveries.clear()
        fake.online = False
        await fake.drop_connections()
        await fake.set_bridge_state(online=False)
        fake.online = True
        await anext(resynced)
        assert z2m.bridge_online is False
    assert rooms.deliveries == bridge(online=False)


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


async def test_rooms_check_their_deadlines_while_the_connection_is_quiet(fake: FakeZ2M) -> None:
    rooms = Rooms()
    transport = TickingTransport(fake, rooms.tick, interval_seconds=0.01, quiet_seconds=0.01)
    async with connected(fake, rooms, transport=transport):
        await rooms.until(lambda: rooms.ticks() >= 3)
    assert rooms.ticks() >= 3
    assert rooms.notes == []


async def test_a_deadline_check_waits_for_the_reports_received_before_it(fake: FakeZ2M) -> None:
    rooms = Rooms()
    transport = TickingTransport(fake, rooms.tick, interval_seconds=0.01, quiet_seconds=0.2)
    async with connected(fake, rooms, transport=transport):
        await rooms.until(lambda: rooms.ticks() == 1)
        rooms.deliveries.clear()
        # The checks are due all along, but each report arrives before the connection is quiet.
        for _ in range(10):
            fake.publish("zigbee2mqtt/pir", b'{"occupancy":true}')
            await asyncio.sleep(0.02)
        await rooms.until(lambda: rooms.ticks() == 1)
    assert rooms.deliveries == [*[("hallway", SensorReportEvent(PIR, True))] * 10, TICK]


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
