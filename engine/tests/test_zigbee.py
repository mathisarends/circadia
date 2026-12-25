import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from homes import example
from z2mify import Z2M, Resynced, SyncTimeout
from z2mify.testing import FakeZ2M, binary, numeric

from circadia.adapters.zigbee import ZigbeeLink, ZigbeeSensors
from circadia.config import Config, load
from circadia.domain import (
    AirReportEvent,
    Event,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    ZigbeeBridgeAvailabilityEvent,
)

CONFIG = load(Path("config/circadia.yml"))
ROOMS = list(CONFIG.rooms)
HALLWAY_MOTION = "0x0000000000000001"
STUDY_PRESENCE = "0x0000000000000002"
KITCHEN_PRESENCE = "0x0000000000000004"
ONLINE = b'{"state":"online"}'
SYNC = "z2mify/sync/circadia-zigbee"
TICK = ("", TickEvent())


async def test_temperature_never_reports_motion_or_lux() -> None:
    config = load(Path("config/climate.yml"))
    rooms = Rooms()
    fake = FakeZ2M(cache_state=False)
    fake.add_device(
        "air",
        ieee=STUDY_PRESENCE,
        exposes=[
            numeric("temperature", unit="°C"),
            numeric("humidity", unit="%"),
            numeric("battery", unit="%"),
        ],
    )
    await fake.report("air", {"temperature": 28, "humidity": 75})
    async with connected(fake, rooms, config=config):
        await fake.report("air", {"temperature": -2, "humidity": 102, "battery": 80})
        await fake.report("air", {"humidity": 65})
    observed = [
        event for _, event in rooms.deliveries if isinstance(event, AirReportEvent)
    ]
    assert observed == [
        AirReportEvent(STUDY_PRESENCE, temperature=-2, battery=80),
        AirReportEvent(STUDY_PRESENCE, humidity=65),
    ]
    assert not rooms.reports()


class Rooms:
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
        ieee=HALLWAY_MOTION,
        exposes=[binary("occupancy"), numeric("illuminance"), numeric("battery")],
    )
    fake.add_device(
        "desk",
        ieee=STUDY_PRESENCE,
        exposes=[numeric("illuminance"), binary("presence")],
    )
    for name in ("pir", "desk"):
        fake.publish(f"zigbee2mqtt/{name}/availability", ONLINE, retain=True)
    return fake


@asynccontextmanager
async def connected(
    fake: FakeZ2M, rooms: Rooms, *, config: Config = CONFIG
) -> AsyncGenerator[Z2M]:
    z2m = fake.client()
    sensors = ZigbeeSensors(config, rooms.deliver, rooms, z2m)
    z2m.on(None, sensors.handle)
    async with asyncio.timeout(5), z2m:
        yield z2m


@asynccontextmanager
async def following(fake: FakeZ2M, rooms: Rooms) -> AsyncGenerator[ZigbeeLink]:
    link = ZigbeeLink(CONFIG, rooms.deliver, rooms)
    async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
        task = tasks.create_task(link.run(fake, rooms.tick))
        try:
            yield link
        finally:
            task.cancel()


@pytest.fixture
def held_markers(
    fake: FakeZ2M, monkeypatch: pytest.MonkeyPatch
) -> asyncio.Queue[bytes]:
    unechoed: asyncio.Queue[bytes] = asyncio.Queue()

    def hold_instead_of_echoing(topic: str, payload: bytes, *, retain: bool) -> None:
        assert topic == SYNC and not retain
        unechoed.put_nowait(payload)

    monkeypatch.setattr(fake, "handle_client_publish", hold_instead_of_echoing)
    return unechoed


def bridge(*, online: bool) -> list[tuple[str, Event]]:
    return [(room, ZigbeeBridgeAvailabilityEvent(online=online)) for room in ROOMS]


async def test_connecting_reports_the_bridge_and_online_sensors(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        pass
    assert rooms.deliveries == [
        *bridge(online=True),
        ("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=True)),
        ("study", SensorAvailabilityEvent(STUDY_PRESENCE, online=True)),
    ]
    assert rooms.notes == []


async def test_each_message_reports_once_with_its_light_level(fake: FakeZ2M) -> None:
    rooms = Rooms()
    async with connected(fake, rooms) as z2m:
        await fake.report("pir", {"occupancy": True, "illuminance": 60, "battery": 83})
        fake.publish("zigbee2mqtt/pir", b'{"illuminance":70,"linkquality":90}')
        fake.publish("zigbee2mqtt/pir", b'{"occupancy":true}')
        fake.publish("zigbee2mqtt/pir", b'{"occupancy":false}')
        fake.publish("zigbee2mqtt/pir", b'{"linkquality":80}')
        await z2m.sync()
        await fake.report("desk", {"presence": True, "illuminance": 12})
    assert rooms.reports() == [
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True, lux=60, battery=83)),
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=None, lux=70)),
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True)),
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=False)),
        ("study", SensorReportEvent(STUDY_PRESENCE, active=True, lux=12)),
    ]


async def test_partial_reports_respect_numeric_motion_values() -> None:
    fake = FakeZ2M(cache_state=False)
    motion = binary("occupancy", value_on=1, value_off=0)
    fake.add_device(
        "pir", ieee=HALLWAY_MOTION, exposes=[motion, numeric("illuminance")]
    )
    rooms = Rooms()
    async with connected(fake, rooms):
        await fake.report("pir", {"occupancy": 1})
        await fake.report("pir", {"illuminance": 34})
        await fake.report("pir", {"occupancy": False})
        await fake.report("pir", {"occupancy": 0})
    assert rooms.reports() == [
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True)),
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=None, lux=34)),
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=False)),
    ]
    assert rooms.notes == [("invalid_payload", "hallway")]


@pytest.mark.parametrize("field", [None, "window_lux"])
async def test_delayed_lux_keeps_its_age_across_partial_reports(
    field: str | None,
) -> None:
    fake = FakeZ2M(cache_state=False)
    fake.add_device(
        "pir",
        ieee=HALLWAY_MOTION,
        exposes=[binary("occupancy"), numeric("illuminance")],
    )
    config = example("circadia", {"rooms/hallway/sensors/door": _pir(lux_field=field)})
    rooms = Rooms()
    now = datetime(2026, 12, 12, 12, 8, tzinfo=UTC)
    z2m = fake.client(clock=lambda: now)
    sensors = ZigbeeSensors(config, rooms.deliver, rooms, z2m)
    z2m.on(None, sensors.handle)
    async with asyncio.timeout(5), z2m:
        await fake.report(
            "pir", {field or "illuminance": 500, "last_seen": "2026-12-12T12:00:00Z"}
        )
        await fake.report("pir", {"occupancy": True})
    assert rooms.reports() == [
        (
            "hallway",
            SensorReportEvent(
                HALLWAY_MOTION, active=None, lux=500, lux_age_seconds=480
            ),
        ),
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True)),
    ]


async def test_partial_reports_do_not_advance_the_motion_timestamp() -> None:
    fake = FakeZ2M(cache_state=False)
    fake.add_device(
        "pir", ieee=HALLWAY_MOTION, exposes=[binary("occupancy"), numeric("battery")]
    )
    rooms = Rooms()
    async with connected(fake, rooms):
        await fake.report(
            "pir", {"occupancy": False, "last_seen": "2026-01-01T10:00:02Z"}
        )
        await fake.report("pir", {"battery": 75, "last_seen": "2026-01-01T10:00:04Z"})
        await fake.report(
            "pir", {"occupancy": True, "last_seen": "2026-01-01T10:00:01Z"}
        )
        await fake.report(
            "pir", {"occupancy": True, "last_seen": "2026-01-01T10:00:03Z"}
        )
    assert rooms.reports() == [
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=False)),
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=None, battery=75)),
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True)),
    ]


@pytest.mark.parametrize("field", [None, "occupied_right"])
@pytest.mark.parametrize("present", [True, False])
async def test_older_presence_cannot_reverse_a_newer_report(
    field: str | None, present: bool
) -> None:
    fake = FakeZ2M(cache_state=False)
    fake.add_device(
        "desk",
        ieee=STUDY_PRESENCE,
        exposes=[binary("presence"), numeric("illuminance"), numeric("battery")],
    )
    chair = {"zigbee": "study/chair", "detects": "presence"}
    if field is not None:
        chair["field"] = field
    config = example("circadia", {"rooms/study/sensors/chair": chair})
    rooms = Rooms()
    now = datetime(2026, 12, 12, 12, 8, tzinfo=UTC)
    z2m = fake.client(clock=lambda: now)
    sensors = ZigbeeSensors(config, rooms.deliver, rooms, z2m)
    z2m.on(None, sensors.handle)
    key = field or "presence"
    async with asyncio.timeout(5), z2m:
        await fake.report("desk", {key: present, "last_seen": "2026-12-12T12:07:58Z"})
        await fake.report(
            "desk",
            {
                key: not present,
                "illuminance": 24,
                "battery": 71,
                "last_seen": "2026-12-12T12:07:56Z",
            },
        )
        await fake.report(
            "desk", {key: not present, "last_seen": "2026-12-12T12:07:57Z"}
        )
        await fake.report(
            "desk", {key: not present, "last_seen": "2026-12-12T12:08:00Z"}
        )
    assert rooms.reports() == [
        ("study", SensorReportEvent(STUDY_PRESENCE, active=present)),
        (
            "study",
            SensorReportEvent(
                STUDY_PRESENCE, active=None, lux=24, battery=71, lux_age_seconds=4
            ),
        ),
        ("study", SensorReportEvent(STUDY_PRESENCE, active=not present)),
    ]


async def test_exposed_properties_and_binary_values_are_decoded(fake: FakeZ2M) -> None:
    presence = binary("presence", value_on="ON", value_off="OFF")
    fake.add_device(
        "kitchen",
        ieee=KITCHEN_PRESENCE,
        exposes=[
            {**presence, "property": "detected"},
            {**numeric("illuminance"), "property": "lux"},
            numeric("battery"),
        ],
    )
    rooms = Rooms()
    async with connected(fake, rooms) as z2m:
        fake.publish("zigbee2mqtt/kitchen", b'{"detected":"ON","lux":0,"battery":42.2}')
        fake.publish("zigbee2mqtt/kitchen", b'{"detected":"OFF"}')
        fake.publish("zigbee2mqtt/kitchen", b'{"detected":"unknown","lux":1}')
        await z2m.sync()
    assert rooms.reports() == [
        (
            "kitchen",
            SensorReportEvent(KITCHEN_PRESENCE, active=True, lux=0, battery=42),
        ),
        ("kitchen", SensorReportEvent(KITCHEN_PRESENCE, active=False)),
        ("kitchen", SensorReportEvent(KITCHEN_PRESENCE, active=None, lux=1)),
    ]
    assert rooms.notes == [("invalid_payload", "kitchen")]


async def test_a_sensor_without_its_reading_is_noted(fake: FakeZ2M) -> None:
    fake.add_device("kitchen", ieee=KITCHEN_PRESENCE, exposes=[numeric("illuminance")])
    fake.add_device("unconfigured_plug", exposes=[numeric("power")])
    rooms = Rooms()
    async with connected(fake, rooms):
        await fake.report("kitchen", {"presence": True, "illuminance": 5})
    assert rooms.notes == [("sensor_without_capability", "kitchen")]
    assert rooms.reports() == [
        ("kitchen", SensorReportEvent(KITCHEN_PRESENCE, active=None, lux=5))
    ]


async def test_a_presence_sensor_that_only_declares_occupancy_reports_it(
    fake: FakeZ2M,
) -> None:
    fake.add_device(
        "kitchen",
        ieee=KITCHEN_PRESENCE,
        exposes=[binary("occupancy"), numeric("illuminance")],
    )
    rooms = Rooms()
    async with connected(fake, rooms):
        await fake.report("kitchen", {"occupancy": True, "illuminance": 4})
    assert rooms.notes == []
    assert rooms.reports() == [
        ("kitchen", SensorReportEvent(KITCHEN_PRESENCE, active=True, lux=4))
    ]


async def test_a_reading_brings_a_sensor_without_availability_online(
    fake: FakeZ2M,
) -> None:
    fake.add_device("kitchen", ieee=KITCHEN_PRESENCE, exposes=[binary("presence")])
    rooms = Rooms()
    async with connected(fake, rooms):
        rooms.deliveries.clear()
        await fake.report("kitchen", {"presence": True})
    assert rooms.deliveries == [
        ("kitchen", SensorAvailabilityEvent(KITCHEN_PRESENCE, online=True)),
        ("kitchen", SensorReportEvent(KITCHEN_PRESENCE, active=True)),
    ]


async def test_configured_keys_replace_the_devices_readings(fake: FakeZ2M) -> None:
    sensor = _pir(field="moving", lux_field="lux", battery_field="charge")
    config = example("circadia", {"rooms/hallway/sensors/door": sensor})
    rooms = Rooms()
    async with connected(fake, rooms, config=config):
        await fake.report(
            "pir", {"occupancy": False, "moving": True, "lux": 3, "charge": 50}
        )
        fake.publish(
            "zigbee2mqtt/pir", b'{"occupancy":true,"illuminance":9,"battery":40}'
        )
        await fake.settle()
    assert rooms.reports() == [
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True, lux=3, battery=50))
    ]
    assert rooms.notes == []


async def test_configured_field_selects_the_exposed_endpoint(fake: FakeZ2M) -> None:
    motion = binary("occupancy", value_on="ON", value_off="OFF")
    fake.remove_device("pir")
    fake.add_device(
        "pir",
        ieee=HALLWAY_MOTION,
        exposes=[
            {**motion, "property": "near", "endpoint": "left"},
            {**motion, "property": "far", "endpoint": "right"},
        ],
    )
    config = example("circadia", {"rooms/hallway/sensors/door": _pir(field="near")})
    rooms = Rooms()
    async with connected(fake, rooms, config=config) as z2m:
        fake.publish("zigbee2mqtt/pir", b'{"near":"OFF","far":"ON"}')
        fake.publish("zigbee2mqtt/pir", b'{"far":"OFF"}')
        await z2m.sync()
    assert rooms.reports() == [
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=False))
    ]
    assert rooms.notes == []


async def test_a_reconnect_forgets_sensors_and_skips_retained_readings(
    fake: FakeZ2M,
) -> None:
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
        ("study", SensorAvailabilityEvent(STUDY_PRESENCE, online=True)),
        ("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=True)),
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
    replayed_outage = ("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=False))
    assert rooms.deliveries == [
        *bridge(online=False),
        replayed_outage,
        *bridge(online=True),
        ("study", SensorAvailabilityEvent(STUDY_PRESENCE, online=True)),
    ]


async def test_live_entry_during_replay_is_delivered_after_the_marker(
    fake: FakeZ2M, held_markers: asyncio.Queue[bytes]
) -> None:
    rooms = Rooms()
    async with following(fake, rooms):
        fake.publish(SYNC, await held_markers.get())
        await fake.settle()
        await fake.drop_connections()
        marker = await held_markers.get()
        fake.publish("zigbee2mqtt/pir", b'{"occupancy":true,"battery":null}')
        await fake.settle()
        assert not rooms.reports()
        fake.publish(SYNC, marker)
        await rooms.until(lambda: bool(rooms.reports()))
        assert rooms.reports() == [
            ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True))
        ]
        assert (
            rooms.deliveries.index(
                ("hallway", ZigbeeBridgeAvailabilityEvent(online=True))
            )
            < len(rooms.deliveries) - 1
        )


async def test_timed_out_replay_discards_activity_from_the_failed_session(
    fake: FakeZ2M, monkeypatch: pytest.MonkeyPatch
) -> None:
    rooms = Rooms()
    z2m = fake.client(sync_timeout_seconds=0.2)
    sensors = ZigbeeSensors(CONFIG, rooms.deliver, rooms, z2m)
    z2m.on(None, sensors.handle)
    echo = fake.handle_client_publish

    def miss_once(_topic: str, _payload: bytes, *, retain: bool) -> None:
        monkeypatch.setattr(fake, "handle_client_publish", echo)
        fake.publish("zigbee2mqtt/pir", b'{"occupancy":true}')

    async with asyncio.timeout(5), z2m:
        resynced = z2m.events(Resynced)
        monkeypatch.setattr(fake, "handle_client_publish", miss_once)
        await fake.drop_connections()
        await anext(resynced)
        await fake.report("pir", {"occupancy": False})
    assert rooms.notes.count(("zigbee_reconnected", "")) == 2
    assert rooms.reports() == [
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=False))
    ]


async def test_a_bridge_that_stopped_during_the_outage_stays_offline(
    fake: FakeZ2M,
) -> None:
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
        ("study", SensorAvailabilityEvent(STUDY_PRESENCE, online=True)),
        ("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=True)),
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
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True)),
        ("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=False)),
    ]


@pytest.mark.parametrize(
    "payload",
    [
        b'{"occupancy":"false"}',
        b'{"occupancy":null}',
        b'{"illuminance":-1}',
        b'{"occupancy":1}',
        b'{"battery":null}',
        b'{"battery":-0.1}',
        b'{"battery":100.1}',
        b'{"battery":101}',
    ],
)
async def test_invalid_readings_are_noted_and_skipped(
    fake: FakeZ2M, payload: bytes
) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        fake.publish("zigbee2mqtt/pir", payload)
        await fake.settle()
    assert rooms.reports() == []
    assert rooms.notes == [("invalid_payload", "hallway")]


@pytest.mark.parametrize("payload", [b'{"illuminance":NaN}', b"[]", b"not json"])
async def test_payloads_that_z2mify_skips_are_journaled_but_never_reach_the_rooms(
    fake: FakeZ2M, payload: bytes
) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        fake.publish("zigbee2mqtt/pir", payload)
        await fake.settle()
    assert rooms.reports() == []
    assert rooms.notes == [("invalid_payload", "")]


async def test_live_decoder_failures_are_journaled_once_per_session(
    fake: FakeZ2M,
) -> None:
    rooms = Rooms()
    for _ in range(2):
        rooms.deliveries.clear()
        async with following(fake, rooms):
            await rooms.until(lambda: bool(rooms.deliveries))
            fake.publish("zigbee2mqtt/pir", b"not json")
            await fake.report("pir", {"occupancy": True})
            await rooms.until(lambda: bool(rooms.reports()))
            assert rooms.reports() == [
                ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True))
            ]
    assert rooms.notes == [("invalid_payload", "")] * 2
    assert rooms.errors == ["Expecting value: line 1 column 1 (char 0)"] * 2


@pytest.mark.parametrize(
    "invalid",
    [
        pytest.param({"illuminance": False}, id="illuminance"),
        pytest.param({"battery": None}, id="battery"),
    ],
)
async def test_invalid_optional_field_preserves_movement(
    fake: FakeZ2M, invalid: dict[str, object]
) -> None:
    rooms = Rooms()
    async with connected(fake, rooms):
        await fake.report("pir", {"occupancy": True, **invalid})
    assert rooms.reports() == [
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True))
    ]
    assert rooms.notes == [("invalid_payload", "hallway")]


async def test_unrelated_traffic_cannot_starve_deadlines(fake: FakeZ2M) -> None:
    fake.add_device("door", exposes=[binary("contact")])
    rooms = Rooms()
    async with following(fake, rooms):
        while rooms.ticks() < 2:
            fake.publish("zigbee2mqtt/door", b'{"contact":true}')
            await asyncio.sleep(0.01)
    assert rooms.ticks() == 2
    assert rooms.notes == []


async def test_a_deadline_check_waits_for_the_reports_before_its_echo(
    fake: FakeZ2M, held_markers: asyncio.Queue[bytes]
) -> None:
    rooms = Rooms()
    async with following(fake, rooms):
        startup = await held_markers.get()
        fake.publish(SYNC, startup)
        marker = await held_markers.get()
        rooms.deliveries.clear()
        fake.publish(SYNC, startup)
        await fake.settle()
        assert rooms.ticks() == 0
        fake.publish("zigbee2mqtt/pir", b'{"occupancy":true}')
        fake.publish(SYNC, marker)
        await rooms.until(lambda: rooms.ticks() == 1)
    assert rooms.deliveries == [
        ("hallway", SensorReportEvent(HALLWAY_MOTION, active=True)),
        TICK,
    ]


async def test_a_lost_session_cannot_trigger_a_check_after_reconnect(
    fake: FakeZ2M, held_markers: asyncio.Queue[bytes]
) -> None:
    rooms = Rooms()
    async with following(fake, rooms):
        fake.publish(SYNC, await held_markers.get())
        old = await held_markers.get()
        rooms.deliveries.clear()
        await fake.drop_connections()
        replay = await held_markers.get()
        fake.publish(SYNC, old)
        await fake.settle()
        assert rooms.deliveries == bridge(online=False)
        fake.publish(SYNC, replay)
        marker = await held_markers.get()
        assert rooms.ticks() == 0
        fake.publish(SYNC, marker)
        await rooms.until(lambda: rooms.ticks() == 1)
    assert rooms.deliveries[-1] == TICK
    assert rooms.notes == [("zigbee_disconnected", ""), ("zigbee_reconnected", "")]


async def test_sync_timeout_skips_one_check_and_keeps_the_session(
    fake: FakeZ2M,
) -> None:
    rooms = Rooms()

    async def missing_echo(_client: Z2M) -> None:
        raise SyncTimeout("missing echo")

    async with following(fake, rooms):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(Z2M, "sync", missing_echo)
            await rooms.until(lambda: bool(rooms.notes))
        assert rooms.ticks() == 0
        await rooms.until(lambda: rooms.ticks() == 1)
    assert rooms.notes == [("zigbee_sync_timeout", "")]
    assert rooms.errors == ["missing echo"]


async def test_follow_retries_until_the_first_connection_succeeds(
    fake: FakeZ2M,
) -> None:
    fake.online = False
    rooms = Rooms()
    async with following(fake, rooms):
        await rooms.until(lambda: bool(rooms.notes))
        fake.online = True
        online = ("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=True))
        await rooms.until(lambda: online in rooms.deliveries)
    assert rooms.notes == [("zigbee_disconnected", "")]
    assert rooms.deliveries[: 2 * len(ROOMS)] == [
        *bridge(online=False),
        *bridge(online=True),
    ]


async def test_a_sensor_reports_to_its_new_room_without_a_reconnect(
    fake: FakeZ2M,
) -> None:
    rooms = Rooms()
    moved = example(
        "circadia",
        {
            "rooms/hallway/sensors/door": {
                "zigbee": "kitchen/radar",
                "detects": "presence",
            },
            "rooms/kitchen/sensors/radar": _pir(),
        },
    )
    async with following(fake, rooms) as link:
        await rooms.until(
            lambda: (
                ("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=True))
                in rooms.deliveries
            )
        )
        await fake.report("pir", {"occupancy": True})
        rooms.deliveries.clear()
        link.rebind(moved)
        assert rooms.deliveries == [
            *bridge(online=True),
            ("study", SensorAvailabilityEvent(STUDY_PRESENCE, online=True)),
            ("kitchen", SensorAvailabilityEvent(HALLWAY_MOTION, online=True)),
        ]
        await fake.report("pir", {"occupancy": True})
    assert rooms.reports() == [
        ("kitchen", SensorReportEvent(HALLWAY_MOTION, active=True))
    ]
    assert rooms.notes == []


async def test_a_new_configuration_waits_for_the_end_of_an_outage(
    fake: FakeZ2M,
) -> None:
    rooms = Rooms()
    smaller = example("circadia", {"rooms/kitchen": None, "rooms/study": None})
    async with following(fake, rooms) as link:
        await rooms.until(lambda: rooms.ticks() > 0)
        fake.online = False
        await fake.drop_connections()
        rooms.deliveries.clear()
        link.rebind(smaller)
        assert rooms.deliveries == []
        fake.online = True
        await rooms.until(lambda: len(rooms.deliveries) >= 2)
    assert rooms.deliveries[:2] == [
        ("hallway", ZigbeeBridgeAvailabilityEvent(online=True)),
        ("hallway", SensorAvailabilityEvent(HALLWAY_MOTION, online=True)),
    ]


def _pir(**fields: str | None) -> dict[str, object]:
    chosen = {name: value for name, value in fields.items() if value is not None}
    return {"zigbee": "hallway/door", "detects": "motion", **chosen}


def _is_report(delivery: tuple[str, Event]) -> bool:
    return isinstance(delivery[1], SensorReportEvent)
