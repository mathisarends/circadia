import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from screens import watch
from z2mify.testing import FakeZ2M, binary, numeric

from circadia.adapters.offline import VirtualClock
from circadia.config import load
from server.application.home_view import HomeView, RoomInfo, SensorChanged, SensorInfo
from server.domain.floorplan import Floorplan
from server.domain.status import SensorStatus
from server.infrastructure.sensor_status import SensorFeed

CONFIG = load(Path("config/circadia.yaml"))
ROOMS = (
    RoomInfo("hallway", "Hallway", lamps=("ceiling",), sensors=(SensorInfo("door", "motion"),)),
    RoomInfo(
        "study",
        "Study",
        lamps=("desk",),
        sensors=(SensorInfo("chair", "presence"), SensorInfo("door", "motion")),
    ),
)
PIR = "0x0000000000000001"  # The hallway's motion sensor at the door.
DESK = "0x0000000000000002"  # The study's presence sensor at the chair.
ONLINE = b'{"state":"online"}'


class Notes:
    def __init__(self) -> None:
        self.records: list[tuple[str, str]] = []

    def record(self, kind: str, room: str, **_fields: object) -> None:
        self.records.append((kind, room))


def zigbee() -> FakeZ2M:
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


async def test_sensors_show_their_readings_by_the_names_of_the_configuration() -> None:
    fake = zigbee()
    clock = VirtualClock(datetime(2026, 3, 1, 17, tzinfo=UTC), ZoneInfo(CONFIG.timezone))
    view = HomeView(ROOMS, Floorplan(), clock)
    notes = Notes()
    screen = await watch(view)

    async with asyncio.TaskGroup() as tasks:
        following = tasks.create_task(SensorFeed(CONFIG, view, notes).run(fake))
        online = await screen.take(2)
        clock.seconds = 30
        await fake.report("pir", {"occupancy": True, "illuminance": 60, "battery": 83})
        [motion] = await screen.take(1)
        await fake.set_bridge_state(online=False)
        offline = await screen.take(3)
        following.cancel()
    await screen.close()

    assert online == [
        SensorChanged(1, "hallway", "door", SensorStatus(online=True)),
        SensorChanged(2, "study", "chair", SensorStatus(online=True)),
    ]
    seen = SensorStatus(online=True, active=True, lux=60, battery=83, reported_at=clock.local())
    assert motion == SensorChanged(3, "hallway", "door", seen)
    # The study's door sensor never reported, but without the bridge it is offline too.
    assert offline == [
        SensorChanged(4, "hallway", "door", replace(seen, online=False)),
        SensorChanged(5, "study", "chair", SensorStatus(online=False)),
        SensorChanged(6, "study", "door", SensorStatus(online=False)),
    ]
    assert notes.records == []
