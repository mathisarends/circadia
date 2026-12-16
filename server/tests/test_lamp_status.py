import asyncio
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from hue_bridge import FakeBridge
from screens import watch

from circadia.adapters.offline import VirtualClock
from circadia.config import load
from server.application.home_view import HomeView, LampChanged, RoomInfo, SensorInfo
from server.domain.floorplan import Floorplan
from server.domain.status import LampStatus
from server.infrastructure.lamp_status import LampFeed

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
HALLWAY = "00000000-0000-4000-8000-000000000001"  # The hallway's ceiling lamp.
DESK = "00000000-0000-4000-8000-000000000002"  # The study's desk lamp.
STRANGER = "00000000-0000-4000-8000-000000000099"  # A lamp no room uses.


def light(key: str, **state: object) -> dict[str, object]:
    return {
        "id": key,
        "owner": {"rid": key, "rtype": "device"},
        "metadata": {"name": key},
        **state,
    }


async def test_lamps_show_their_state_and_every_later_change() -> None:
    bridge = FakeBridge()
    bridge.inventory["light"] = [
        light(
            HALLWAY,
            on={"on": True},
            dimming={"brightness": 45.0},
            color_temperature={"mirek": 370, "mirek_valid": True},
        ),
        light(STRANGER, on={"on": True}),
    ]
    clock = VirtualClock(datetime(2026, 3, 1, 17, tzinfo=UTC), ZoneInfo(CONFIG.timezone))
    view = HomeView(ROOMS, Floorplan(), clock)
    screen = await watch(view)

    async with bridge.hue, asyncio.TaskGroup() as tasks:
        following = tasks.create_task(LampFeed(bridge.hue, CONFIG, view).run())
        [caught_up] = await screen.take(1)
        bridge.report("light", STRANGER, on={"on": False})
        bridge.report(
            "light",
            HALLWAY,
            color={"xy": {"x": 0.675, "y": 0.322}},
            color_temperature={"mirek": None, "mirek_valid": False},
        )
        bridge.report("light", DESK, on={"on": True}, dimming={"brightness": 80.0})
        bridge.report("light", HALLWAY, on={"on": False})
        changes = await screen.take(3)
        following.cancel()
    await screen.close()

    warm = LampStatus(on=True, brightness=45.0, kelvin=2703)
    assert caught_up == LampChanged(1, "hallway", "ceiling", warm)
    assert changes == [
        LampChanged(2, "hallway", "ceiling", LampStatus(on=True, brightness=45.0, color="#ff4700")),
        LampChanged(3, "study", "desk", LampStatus(on=True, brightness=80.0)),
        LampChanged(
            4, "hallway", "ceiling", LampStatus(on=False, brightness=45.0, color="#ff4700")
        ),
    ]


def follow(bridge: FakeBridge) -> tuple[LampFeed, HomeView]:
    clock = VirtualClock(datetime(2026, 3, 1, 17, tzinfo=UTC), ZoneInfo(CONFIG.timezone))
    view = HomeView(ROOMS, Floorplan(), clock)
    return LampFeed(bridge.hue, CONFIG, view), view


async def test_lamps_catch_up_on_what_changed_while_the_stream_was_down() -> None:
    bridge = FakeBridge()
    bridge.inventory["light"] = [light(HALLWAY, on={"on": True}, dimming={"brightness": 45.0})]
    feed, view = follow(bridge)
    screen = await watch(view)

    async with bridge.hue, asyncio.TaskGroup() as tasks:
        following = tasks.create_task(feed.run())
        before = await screen.take(1)
        bridge.inventory["light"][0]["dimming"] = {"brightness": 70.0}
        bridge.disconnect()
        after = await screen.take(1)
        following.cancel()
    await screen.close()

    assert before == [LampChanged(1, "hallway", "ceiling", LampStatus(on=True, brightness=45.0))]
    assert after == [LampChanged(2, "hallway", "ceiling", LampStatus(on=True, brightness=70.0))]


async def test_lamps_follow_their_changes_even_without_the_inventory(
    caplog: pytest.LogCaptureFixture,
) -> None:
    bridge = FakeBridge()
    bridge.inventory["light"] = [{"id": "not a lamp"}]
    feed, view = follow(bridge)
    screen = await watch(view)

    async with bridge.hue, asyncio.TaskGroup() as tasks:
        following = tasks.create_task(feed.run())
        bridge.report("light", HALLWAY, on={"on": True})
        changes = await screen.take(1)
        following.cancel()
    await screen.close()

    assert changes == [LampChanged(1, "hallway", "ceiling", LampStatus(on=True))]
    assert "Hue light states unavailable" in caplog.text
