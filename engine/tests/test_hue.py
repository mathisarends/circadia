import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2
import pytest
from homes import example
from hue_bridge import FakeBridge, until
from hueify import Hue
from structlog.testing import capture_logs

from circadia.adapters.hue import HueLights, connect_hue
from circadia.adapters.offline import VirtualClock
from circadia.application import LightUnavailable
from circadia.config import Config, load
from circadia.domain import (
    ApplyScene,
    Levels,
    LightAvailabilityEvent,
    ManualLightChangeEvent,
    RestoreManual,
    TurnOff,
)

_WARM = {"color_temperature": {"mirek": 400}}
_RED = {"color": {"xy": {"x": 0.6, "y": 0.3}}}


def virtual_clock() -> VirtualClock:
    return VirtualClock(datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo("Europe/Berlin"))


def lamp_id(config: Config, room: str, name: str) -> str:
    return str(config.rooms[room].settings.lamps[name].hue)


@pytest.mark.parametrize(
    ("manual", "prop", "restored"),
    [
        ({"on": {"on": False}}, "power", {"on": {"on": False}}),
        (
            {"dimming": {"brightness": 82}},
            "brightness",
            {
                "on": {"on": True},
                "dimming": {"brightness": 82},
                "color_temperature": {"mirek": 417},
            },
        ),
    ],
)
async def test_phase_fade_accepts_progress_but_keeps_manual_off_and_dimming(
    manual: dict[str, object], prop: str, restored: dict[str, object]
) -> None:
    config = load(Path("config/ambient.yml"))
    lamp = lamp_id(config, "wohnzimmer", "stehlampe")
    ceiling = lamp_id(config, "wohnzimmer", "decke")
    bridge = FakeBridge()
    clock = virtual_clock()
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []

    async with bridge.follow(
        config, clock, lambda _room, event: reports.append(event)
    ) as lights:
        await lights.apply("wohnzimmer", ApplyScene("hell"))
        await lights.apply("wohnzimmer", ApplyScene("abendrot", 900))
        clock.seconds += 450
        bridge.report(
            "light", lamp, dimming={"brightness": 60}, color_temperature={"mirek": 334}
        )
        bridge.report("light", ceiling, dimming={"brightness": 42.5})
        await bridge.settle()
        assert not reports
        bridge.report("light", lamp, **manual)
        await bridge.settle()
        tv_light_still_on = True
        assert reports == [
            ManualLightChangeEvent(
                on=tv_light_still_on, light=lamp, properties=frozenset({prop})
            )
        ]
        bridge.writes.clear()
        await lights.apply(
            "wohnzimmer", ApplyScene("hell", protected=frozenset({lamp}))
        )
        assert set(dict(bridge.writes)) == {
            ceiling,
            lamp_id(config, "wohnzimmer", "tv_licht"),
        }
        bridge.writes.clear()
        await lights.apply("wohnzimmer", RestoreManual(frozenset({lamp})))
        assert bridge.writes == [(lamp, {**restored, "dynamics": {"duration": 0}})]


async def test_restoring_partial_manual_adjustments_targets_only_the_returned_lamp() -> (
    None
):
    config = load(Path("config/ambient.yml"))
    lamp = lamp_id(config, "wohnzimmer", "stehlampe")
    bridge = FakeBridge()
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []

    async with bridge.follow(
        config, virtual_clock(), lambda _room, event: reports.append(event)
    ) as lights:
        bridge.report("light", lamp, on={"on": True}, color_temperature={"mirek": 300})
        bridge.report("light", lamp, dimming={"brightness": 88})
        bridge.report("light", lamp, color={"xy": {"x": 0.41, "y": 0.39}})
        await bridge.settle()
        restore = RestoreManual(frozenset({lamp}), 0.2)
        assert await lights.apply("wohnzimmer", restore) is True
        desired = {
            "on": {"on": True},
            "dimming": {"brightness": 88},
            "color": {"xy": {"x": 0.41, "y": 0.39}},
            "dynamics": {"duration": 200},
        }
        assert bridge.writes == [(lamp, desired)]
        bridge.report("light", lamp, **desired)
        await bridge.settle()
        assert len(reports) == 3


async def test_hue_distinguishes_smart_off_from_lamp_power_loss_and_stream_gaps() -> (
    None
):
    config = load(Path("config/ambient.yml"))
    room = "wohnzimmer"
    lamp = lamp_id(config, "wohnzimmer", "stehlampe")
    owner = {"rid": "00000000-0000-4000-8000-000000000050", "rtype": "device"}
    link = "00000000-0000-4000-8000-000000000051"
    clock = virtual_clock()
    reports: list[tuple[str, ManualLightChangeEvent | LightAvailabilityEvent]] = []
    bridge = FakeBridge()
    for index, key in enumerate(config.lights_for(room)):
        device = owner if str(key) == lamp else {"rid": str(key), "rtype": "device"}
        bridge.inventory["light"].append(
            {
                "id": str(key),
                "owner": device,
                "metadata": {"name": str(index)},
                "on": {"on": str(key) == lamp},
                "dimming": {"brightness": 45},
            }
        )
    connectivity: dict[str, object] = {
        "id": link,
        "owner": owner,
        "status": "connected",
    }
    bridge.inventory["zigbee_connectivity"].append(connectivity)

    def observe(
        name: str, event: ManualLightChangeEvent | LightAvailabilityEvent
    ) -> None:
        reports.append((name, event))

    async with bridge.follow(config, clock, observe):
        assert reports == []
        for row in bridge.inventory["light"]:
            row["dimming"] = {"brightness": 70}
        bridge.disconnect()
        await bridge.settle()
        assert reports == [
            (
                room,
                ManualLightChangeEvent(
                    on=True, light=lamp, properties=frozenset({"brightness"})
                ),
            )
        ]
        reports.clear()
        bridge.report("light", lamp, on={"on": False})
        await bridge.settle()
        off_change = ManualLightChangeEvent(
            on=False, light=lamp, properties=frozenset({"power"})
        )
        assert reports == [(room, off_change)]
        reports.clear()
        for value in (
            "connectivity_issue",
            "connectivity_issue",
            "connected",
            "connected",
        ):
            bridge.report("zigbee_connectivity", link, status=value)
            bridge.report("light", lamp, on={"on": True})
        await bridge.settle()
        assert reports == [
            (room, LightAvailabilityEvent(lamp, online=False)),
            (room, LightAvailabilityEvent(lamp, online=True)),
        ]
        clock.seconds += 2
        bridge.report("light", lamp, on={"on": False})
        await bridge.settle()
        assert reports[-1] == (room, off_change)
        reports.clear()
        bridge.disconnect()
        await bridge.settle()
        assert reports == [
            (
                room,
                ManualLightChangeEvent(
                    on=True, light=lamp, properties=frozenset({"power"})
                ),
            )
        ]
        for value in ("connectivity_issue", "connected"):
            connectivity["status"] = value
            bridge.disconnect()
            await bridge.settle()
        assert reports[-2:] == [
            (room, LightAvailabilityEvent(lamp, online=False)),
            (room, LightAvailabilityEvent(lamp, online=True)),
        ]


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (_WARM, {"color_temperature": {"mirek": 250}}, {"color_temperature"}),
        (_WARM, {"color_temperature": {"mirek": 401}}, set()),
        (
            _WARM,
            {"color_temperature": {"mirek": 400, "mirek_valid": False}} | _RED,
            {"color"},
        ),
        (_RED, {"color": {"xy": {"x": 0.2, "y": 0.3}}}, {"color"}),
        (_WARM, {"on": {"on": False}, "dimming": {"brightness": 10}}, {"power"}),
    ],
)
async def test_changes_missed_by_the_stream_are_found_after_a_reconnect(
    before: dict[str, object], after: dict[str, object], expected: set[str]
) -> None:
    config = load(Path("config/ambient.yml"))
    lamp = lamp_id(config, "wohnzimmer", "stehlampe")
    bridge = FakeBridge()
    row: dict[str, object] = {
        "id": lamp,
        "owner": {"rid": lamp, "rtype": "device"},
        "metadata": {"name": "fixture"},
        "on": {"on": True},
        "dimming": {"brightness": 45},
        **before,
    }
    bridge.inventory["light"].append(row)
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []

    async with bridge.follow(
        config, virtual_clock(), lambda _room, event: reports.append(event)
    ):
        row.update(after)
        bridge.disconnect()
        await bridge.settle()

    changes = [e.properties for e in reports if isinstance(e, ManualLightChangeEvent)]
    assert changes == ([frozenset(expected)] if expected else [])


async def test_changes_during_the_inventory_after_a_reconnect_are_kept() -> None:
    config = load(Path("config/ambient.yml"))
    lamp = lamp_id(config, "wohnzimmer", "stehlampe")
    bridge = FakeBridge()
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []

    async with bridge.follow(
        config, virtual_clock(), lambda _room, event: reports.append(event)
    ):
        bridge.inventory_ready.clear()
        bridge.disconnect()
        bridge.report("light", lamp, on={"on": True})
        await until(lambda: bridge.hue.events.pending_events > 0)
        assert not reports
        bridge.inventory_ready.set()
        await bridge.settle()
        assert [event.light for event in reports] == [lamp]


async def test_lights_are_followed_again_after_missing_too_many_events() -> None:
    config = load(Path("config/ambient.yml"))
    lamp = lamp_id(config, "wohnzimmer", "stehlampe")
    bridge = FakeBridge()
    row: dict[str, object] = {
        "id": lamp,
        "owner": {"rid": lamp, "rtype": "device"},
        "metadata": {"name": "fixture"},
        "on": {"on": True},
        "dimming": {"brightness": 45},
    }
    bridge.inventory["light"].append(row)
    reports: asyncio.Queue[ManualLightChangeEvent | LightAvailabilityEvent] = (
        asyncio.Queue()
    )

    async with bridge.follow(
        config, virtual_clock(), lambda _room, event: reports.put_nowait(event)
    ):
        bridge.inventory_ready.clear()
        bridge.disconnect()
        for _ in range(300):
            bridge.report("motion", lamp)
        await bridge.settle()
        with capture_logs() as logs:
            bridge.inventory_ready.set()
            await until(lambda: bool(logs))
        await bridge.settle()
        assert reports.empty()
        bridge.report("light", lamp, dimming={"brightness": 70})
        dim = ManualLightChangeEvent(
            on=True, light=lamp, properties=frozenset({"brightness"})
        )
        assert await asyncio.wait_for(reports.get(), 5) == dim
    [overflow] = logs
    assert overflow["event"] == "hue.events_overflowed"
    assert overflow["log_level"] == "warning"


async def test_an_unreadable_bridge_is_logged_by_error_type_only() -> None:
    async def fail(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(503)

    bridge = FakeBridge(fail)
    del bridge.inventory["light"]
    with capture_logs() as logs:
        async with bridge.follow(
            load(Path("config/ambient.yml")),
            virtual_clock(),
            lambda _room, _event: None,
        ):
            pass
    assert logs == [
        {
            "event": "hue.connectivity_unavailable",
            "error_type": "HTTPStatusError",
            "log_level": "warning",
        }
    ]


async def test_a_rejected_key_is_tried_again() -> None:
    config = load(Path("config/circadia.yml"))
    light = lamp_id(config, "hallway", "ceiling")
    bridge = FakeBridge()
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []

    async with bridge.follow(
        config, virtual_clock(), lambda _room, event: reports.append(event)
    ) as lights:
        bridge.rejections = 1
        bridge.disconnect()
        await until(lambda: not bridge.hue.events.running)
        with pytest.raises(LightUnavailable, match="disconnected"):
            await lights.apply("hallway", ApplyScene("bright"))
        bridge.report("light", light, on={"on": False})
        await bridge.settle()
        assert reports == [
            ManualLightChangeEvent(
                on=False, light=light, properties=frozenset({"power"})
            )
        ]
        assert await lights.apply("hallway", ApplyScene("bright")) is True


async def test_per_lamp_scene_starts_together_and_uses_hue_milliseconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load(Path("config/ambient.yml"))
    writes: dict[str, dict[str, object]] = {}
    started = asyncio.Event()

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        light = request.url.path.split("/")[-1]
        writes[light] = json.loads(request.content)
        if len(writes) == 3:
            started.set()
        await asyncio.wait_for(started.wait(), 2)
        return httpx2.Response(
            200,
            json={"data": [{"rid": light, "rtype": "light"}], "errors": []},
            request=request,
        )

    async with Hue(
        bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture"
    ) as hue:
        lights = HueLights(hue, config, virtual_clock())
        monkeypatch.setattr(type(hue.events), "connected", True)
        monkeypatch.setattr(httpx2.AsyncClient, "send", send)
        assert await lights.apply("wohnzimmer", ApplyScene("abendrot", 0.2)) is True
        floor, tv, ceiling = (str(key) for key in config.lights_for("wohnzimmer"))
        assert writes[floor]["dimming"] == {"brightness": 35}
        assert writes[floor]["color_temperature"] == {"mirek": 417}
        assert writes[tv]["color"] and "color_temperature" not in writes[tv]
        assert writes[ceiling]["on"] == {"on": False}
        assert writes[tv]["dynamics"] == {"duration": 200}
        assert await lights.apply("wohnzimmer", TurnOff(8)) is False
        assert writes[floor]["dynamics"] == {"duration": 8000}


async def test_rest_command_and_own_vs_manual_stream_updates() -> None:
    config = load(Path("config/circadia.yml"))
    light = lamp_id(config, "hallway", "ceiling")
    changes: list[tuple[str, ManualLightChangeEvent]] = []
    bridge = FakeBridge()
    clock = virtual_clock()

    def manual(
        room: str, event: ManualLightChangeEvent | LightAvailabilityEvent
    ) -> None:
        assert isinstance(event, ManualLightChangeEvent)
        changes.append((room, event))

    with pytest.raises(LightUnavailable):
        await HueLights(bridge.hue, config, clock).apply(
            "hallway", ApplyScene("bright")
        )
    async with bridge.follow(config, clock, manual) as lights:
        await lights.apply("hallway", ApplyScene("bright"))
        [(written, update)] = bridge.writes
        assert written == light
        assert update["color_temperature"] == {"mirek": 223}
        assert update["dimming"] == {"brightness": 85} and update["on"] == {"on": True}
        for brightness in [84.8, 42]:
            bridge.report("light", light, dimming={"brightness": brightness})
        await bridge.settle()
        dim = ManualLightChangeEvent(
            on=True, light=light, properties=frozenset({"brightness"})
        )
        assert changes == [("hallway", dim)]
        await lights.apply("hallway", TurnOff())
        assert bridge.writes[1][1]["on"] == {"on": False}
        bridge.report("light", light, on={"on": False})
        bridge.report("light", light, on={"on": False}, dimming={"brightness": 42})
        await bridge.settle()
        assert changes == [("hallway", dim)]
        clock.seconds = 4
        bridge.report("light", light, on={"on": False})
        await bridge.settle()
        assert changes == [
            ("hallway", dim),
            (
                "hallway",
                ManualLightChangeEvent(
                    on=False, light=light, properties=frozenset({"power"})
                ),
            ),
        ]


def living_room_bridge(config: Config) -> FakeBridge:
    bridge = FakeBridge()
    children = []
    for index, key in enumerate(config.lights_for("wohnzimmer")):
        owner = {
            "rid": f"00000000-0000-4000-8000-00000000004{index}",
            "rtype": "device",
        }
        children.append(owner)
        bridge.inventory["light"].append(
            {
                "id": str(key),
                "owner": owner,
                "metadata": {"name": str(index)},
                "on": {"on": False},
            }
        )
    bridge.inventory["room"].append(
        {
            "id": str(config.rooms["wohnzimmer"].settings.hue_room),
            "metadata": {"name": "Wohnzimmer", "archetype": "living_room"},
            "children": children,
            "services": [
                {
                    "rid": "00000000-0000-4000-8000-000000000050",
                    "rtype": "grouped_light",
                }
            ],
        }
    )
    return bridge


async def test_whole_room_uses_one_write_and_tracks_each_lamp() -> None:
    config = example("ambient")
    bridge = living_room_bridge(config)
    lamps = {str(key) for key in config.lights_for("wohnzimmer")}
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []
    async with bridge.follow(
        config, virtual_clock(), lambda _room, event: reports.append(event)
    ) as lights:
        assert await lights.apply("wohnzimmer", ApplyScene("hell", 0.2)) is True
        [(group, update)] = bridge.writes
        assert group == "00000000-0000-4000-8000-000000000050"
        assert update["dynamics"] == {"duration": 200}
        assert update["dimming"] == {"brightness": 85}
        for lamp in lamps:
            bridge.report("light", lamp, **update)
        await bridge.settle()
        assert reports == []
        assert await lights.apply("wohnzimmer", TurnOff(8)) is False
        assert bridge.writes[1] == (
            group,
            {"on": {"on": False}, "dynamics": {"duration": 8000}},
        )
        bridge.writes.clear()
        await lights.apply("wohnzimmer", ApplyScene("abendrot"))
        assert set(dict(bridge.writes)) == lamps
        bridge.writes.clear()
        protected = frozenset({lamp_id(config, "wohnzimmer", "decke")})
        await lights.apply("wohnzimmer", ApplyScene("hell", protected=protected))
        assert set(dict(bridge.writes)) == lamps - protected


async def test_changed_membership_and_unconfigured_sibling_block_the_group() -> None:
    config = example("ambient")
    bridge = living_room_bridge(config)
    room = bridge.inventory["room"][0]
    lamps = {str(key) for key in config.lights_for("wohnzimmer")}
    async with bridge.follow(config, virtual_clock(), lambda *_: None) as lights:
        bridge.report("room", str(room["id"]), children=[])
        await bridge.settle()
        await lights.apply("wohnzimmer", ApplyScene("hell"))
        assert set(dict(bridge.writes)) == lamps
        bridge.writes.clear()
        bridge.inventory["light"].append(
            {**bridge.inventory["light"][0], "id": lamp_id(config, "flur", "flurlicht")}
        )
        bridge.disconnect()
        await bridge.settle()
        await lights.apply("wohnzimmer", TurnOff())
        assert set(dict(bridge.writes)) == lamps


async def test_only_a_change_to_device_services_invalidates_the_room_group() -> None:
    config = example("ambient")
    bridge = living_room_bridge(config)
    device = "00000000-0000-4000-8000-000000000040"
    async with bridge.follow(config, virtual_clock(), lambda *_: None) as lights:
        bridge.report("device", device, metadata={"name": "Renamed"})
        await bridge.settle()
        await lights.apply("wohnzimmer", ApplyScene("hell"))
        assert [key for key, _ in bridge.writes] == [
            "00000000-0000-4000-8000-000000000050"
        ]

        bridge.writes.clear()
        bridge.report("device", device, services=[])
        await bridge.settle()
        await lights.apply("wohnzimmer", TurnOff())
        assert set(dict(bridge.writes)) == {
            str(key) for key in config.lights_for("wohnzimmer")
        }


async def test_room_reassignment_without_moving_lamps_drops_the_old_group() -> None:
    config = example("ambient")
    bridge = living_room_bridge(config)
    moved = example(
        "ambient", {"ids/hue_rooms/Wohnzimmer": "00000000-0000-4000-8000-000000000080"}
    )
    async with bridge.follow(config, virtual_clock(), lambda *_: None) as lights:
        lights.rebind(moved)
        await bridge.settle()
        await lights.apply("wohnzimmer", ApplyScene("hell"))
        assert set(dict(bridge.writes)) == {
            str(key) for key in moved.lights_for("wohnzimmer")
        }


async def test_missing_room_snapshot_keeps_individual_lamps_working() -> None:
    config = example("ambient")
    bridge = living_room_bridge(config)
    bridge.inventory["room"] = [{"id": "invalid"}]
    async with bridge.follow(config, virtual_clock(), lambda *_: None) as lights:
        assert await lights.apply("wohnzimmer", ApplyScene("hell")) is True
        assert set(dict(bridge.writes)) == {
            str(key) for key in config.lights_for("wohnzimmer")
        }


async def test_prepared_scene_skips_reads_until_the_scene_is_edited() -> None:
    scene = "00000000-0000-4000-8000-000000000070"
    config = example(
        "ambient",
        {"rooms/flur/hue_scenes": {"red": "Red"}, "ids/hue_scenes/Flur/Red": scene},
    )
    lamp = lamp_id(config, "flur", "flurlicht")
    room = str(config.rooms["flur"].settings.hue_room)
    bridge = FakeBridge()
    bridge.inventory["scene"].append(
        {
            "id": scene,
            "metadata": {"name": "Red"},
            "group": {"rid": room, "rtype": "room"},
            "actions": [
                {
                    "target": {"rid": lamp, "rtype": "light"},
                    "action": {"on": {"on": True}},
                }
            ],
        }
    )
    async with bridge.follow(config, virtual_clock(), lambda *_: None) as lights:
        await lights.apply("flur", ApplyScene("red"))
        bridge.report("scene", scene, status={"active": "static"})
        await bridge.settle()
        await lights.apply("flur", ApplyScene("red"))
        assert (
            bridge.writes
            == [(scene, {"recall": {"action": "active", "duration": 0}})] * 2
        )
        bridge.inventory[f"scene/{scene}"] = [
            {**bridge.inventory["scene"][0], "actions": []}
        ]
        bridge.report("scene", scene, actions=[])
        await bridge.settle()
        with pytest.raises(LightUnavailable, match="assigned to this room"):
            await lights.apply("flur", ApplyScene("red"))
        assert len(bridge.writes) == 2
        bridge.disconnect()
        await bridge.settle()
        assert await lights.apply("flur", ApplyScene("red")) is True
        assert len(bridge.writes) == 3


@pytest.fixture
def hallway_with_scene() -> Config:
    return example(
        "circadia",
        {
            "rooms/hallway/lamps/wall": {"hue": "Hallway wall"},
            "rooms/hallway/hue_room": "Hallway",
            "rooms/hallway/hue_scenes": {"red": "Abendrot"},
            "rooms/hallway/scenes": {
                "half": {"base": "red", "brightness_factor": 0.5},
                "movie": {
                    "base": "red",
                    "brightness_factor": 0.2,
                    "lamps": {"ceiling": "off"},
                },
                "moving": {"base": "red", "dynamic": True, "brightness": 35},
                "fixed": {"base": "red", "brightness": 30},
            },
            "ids/hue_rooms/Hallway": "00000000-0000-4000-8000-000000000030",
            "ids/hue_lamps/Hallway wall": "00000000-0000-4000-8000-000000000010",
            "ids/hue_scenes/Hallway/Abendrot": "00000000-0000-4000-8000-000000000020",
        },
    )


async def test_native_scene_rejects_a_light_outside_the_room(
    hallway_with_scene: Config,
) -> None:
    scene_id = str(hallway_with_scene.rooms["hallway"].settings.hue_scenes["red"])
    light = lamp_id(hallway_with_scene, "hallway", "ceiling")
    outside = lamp_id(hallway_with_scene, "study", "desk")
    requests: list[tuple[str, str, bytes]] = []

    async def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append((request.method, request.url.path, request.content))
        scene = {
            "id": scene_id,
            "metadata": {"name": "Abendrot"},
            "group": {
                "rid": str(hallway_with_scene.rooms["hallway"].settings.hue_room),
                "rtype": "room",
            },
            "actions": [
                {
                    "target": {"rid": target, "rtype": "light"},
                    "action": {"on": {"on": True}},
                }
                for target in (light, outside)
            ],
        }
        return httpx2.Response(200, json={"data": [scene], "errors": []})

    bridge = FakeBridge(respond)
    async with bridge.follow(
        hallway_with_scene, virtual_clock(), lambda *_: None
    ) as lights:
        with pytest.raises(LightUnavailable, match="assigned to this room"):
            await lights.apply("hallway", ApplyScene("red"))
        assert requests == [("GET", f"/clip/v2/resource/scene/{scene_id}", b"")]


async def test_native_scene_recall_and_colored_light_feedback(
    hallway_with_scene: Config,
) -> None:
    config = hallway_with_scene
    scene_id = str(config.rooms["hallway"].settings.hue_scenes["red"])
    second_light = lamp_id(config, "hallway", "wall")
    light = lamp_id(config, "hallway", "ceiling")
    scene_path = f"/clip/v2/resource/scene/{scene_id}"
    red = {"color": {"xy": {"x": 0.62, "y": 0.31}}, "on": {"on": True}}
    dim = {"dimming": {"brightness": 20}, "on": {"on": True}}
    feedback: list[ManualLightChangeEvent] = []
    requests: list[tuple[str, str, bytes]] = []

    async def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append((request.method, request.url.path, request.content))
        if request.method == "GET":
            resource = {
                "id": scene_id,
                "metadata": {"name": "Abendrot"},
                "group": {"rid": scene_id, "rtype": "room"},
                "actions": [
                    {"target": {"rid": light, "rtype": "light"}, "action": red},
                    {"target": {"rid": second_light, "rtype": "light"}, "action": dim},
                ],
            }
        elif request.url.path == scene_path:
            bridge.report("light", light, **red)
            bridge.report("light", second_light, **dim)
            await bridge.settle()
            resource = {"rid": scene_id, "rtype": "scene"}
        else:
            resource = {"rid": light, "rtype": "light"}
        return httpx2.Response(200, json={"data": [resource], "errors": []})

    def manual(
        room: str, event: ManualLightChangeEvent | LightAvailabilityEvent
    ) -> None:
        assert isinstance(event, ManualLightChangeEvent)
        assert room == "hallway"
        feedback.append(event)

    bridge = FakeBridge(respond)
    async with bridge.follow(config, virtual_clock(), manual) as lights:
        assert await lights.apply("hallway", ApplyScene("red")) is True
        assert [(method, path) for method, path, _ in requests] == [
            ("GET", scene_path),
            ("PUT", scene_path),
        ]
        assert json.loads(requests[1][2]) == {
            "recall": {"action": "active", "duration": 0}
        }
        bridge.report("light", second_light, on={"on": False})
        await bridge.settle()
        assert feedback == [
            ManualLightChangeEvent(
                on=True, light=second_light, properties=frozenset({"power"})
            )
        ]
        requests.clear()
        await lights.apply("hallway", ApplyScene("red", 2, frozenset({second_light})))
        assert [(method, path) for method, path, _ in requests] == [
            ("PUT", f"/clip/v2/resource/light/{light}"),
        ]
        assert json.loads(requests[0][2]) == {**red, "dynamics": {"duration": 2000}}


@pytest.mark.parametrize("failure", ["device unreachable", "no answer"])
async def test_failed_write_is_reported_and_not_mistaken_for_an_echo(
    failure: str,
) -> None:
    config = load(Path("config/circadia.yml"))
    light = lamp_id(config, "hallway", "ceiling")
    changes: list[ManualLightChangeEvent] = []

    async def respond(request: httpx2.Request) -> httpx2.Response:
        if failure == "no answer":
            raise httpx2.ReadTimeout(failure, request=request)
        return httpx2.Response(
            200, json={"data": [], "errors": [{"description": failure}]}
        )

    def manual(
        _room: str, event: ManualLightChangeEvent | LightAvailabilityEvent
    ) -> None:
        assert isinstance(event, ManualLightChangeEvent)
        changes.append(event)

    bridge = FakeBridge(respond)
    async with bridge.follow(config, virtual_clock(), manual) as lights:
        with pytest.raises(LightUnavailable, match=failure):
            await lights.apply("hallway", TurnOff())
        bridge.report("light", light, on={"on": False})
        await bridge.settle()
        assert changes == [
            ManualLightChangeEvent(
                on=False, light=light, properties=frozenset({"power"})
            )
        ]


async def test_scene_removed_by_a_reload_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load(Path("config/circadia.yml"))
    async with Hue(
        bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture"
    ) as hue:
        monkeypatch.setattr(type(hue.events), "connected", True)
        lights = HueLights(hue, config, virtual_clock())
        with pytest.raises(LightUnavailable, match="no longer configured"):
            await lights.apply("hallway", ApplyScene("removed"))


async def test_connecting_without_credentials_names_the_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in ("HUE_BRIDGE_IP", "HUE_APP_KEY"):
        monkeypatch.delenv(key, raising=False)
    config = load(Path("config/circadia.yml"))
    with pytest.raises(ValueError, match="HUE_BRIDGE_IP and HUE_APP_KEY"):
        async with connect_hue(config, virtual_clock()):
            pytest.fail("Connected without credentials")


async def test_a_moved_lamp_belongs_to_its_new_room_at_once() -> None:
    config = load(Path("config/circadia.yml"))
    ceiling = lamp_id(config, "hallway", "ceiling")
    moved = example(
        "circadia",
        {
            "rooms/hallway/lamps/ceiling/hue": "Study Desk",
            "rooms/study/lamps/desk/hue": "Hallway Ceiling",
        },
    )
    bridge = FakeBridge()
    reports: list[tuple[str, ManualLightChangeEvent | LightAvailabilityEvent]] = []

    async with bridge.follow(
        config, virtual_clock(), lambda room, event: reports.append((room, event))
    ) as lights:
        bridge.report("light", ceiling, on={"on": True})
        await bridge.settle()
        lights.rebind(moved)
        await bridge.settle()
        bridge.report("light", ceiling, on={"on": False})
        await bridge.settle()
        assert [(room, event.light) for room, event in reports] == [
            ("hallway", ceiling),
            ("study", ceiling),
        ]
        await lights.apply("study", ApplyScene("bright"))
        assert [light for light, _ in bridge.writes] == [ceiling]


async def test_a_changed_plan_keeps_the_current_watch() -> None:
    config = load(Path("config/circadia.yml"))
    ceiling = lamp_id(config, "hallway", "ceiling")
    bridge = FakeBridge()
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []

    async with bridge.follow(
        config, virtual_clock(), lambda _room, event: reports.append(event)
    ) as lights:
        await lights.apply("hallway", ApplyScene("bright"))
        lights.rebind(example("circadia", {"scenes/bright/brightness": 60}))
        bridge.report("light", ceiling, dimming={"brightness": 85})
        await bridge.settle()
        assert not reports
        await lights.apply("hallway", ApplyScene("bright"))
        assert bridge.writes[-1][1]["dimming"] == {"brightness": 60}


async def test_a_failed_lamp_write_waits_for_the_rest_of_the_room() -> None:
    config = load(Path("config/ambient.yml"))
    failing = lamp_id(config, "wohnzimmer", "stehlampe")
    requested: list[str] = []
    release = asyncio.Event()

    async def respond(request: httpx2.Request) -> httpx2.Response:
        light = request.url.path.split("/")[-1]
        requested.append(light)
        if light == failing:
            return httpx2.Response(
                200, json={"data": [], "errors": [{"description": "gone"}]}
            )
        await asyncio.wait_for(release.wait(), 5)
        return httpx2.Response(200, json={"data": [{"rid": light, "rtype": "light"}]})

    bridge = FakeBridge(respond)
    async with bridge.follow(config, virtual_clock(), lambda *_: None) as lights:
        turning_off = asyncio.create_task(lights.apply("wohnzimmer", TurnOff()))
        await until(lambda: len(requested) == 3)
        finished, _ = await asyncio.wait({turning_off}, timeout=0.1)
        assert not finished
        release.set()
        with pytest.raises(LightUnavailable, match="gone"):
            await asyncio.wait_for(turning_off, 5)


async def test_a_scene_edited_during_its_read_is_read_again() -> None:
    scene = "00000000-0000-4000-8000-000000000070"
    config = example(
        "ambient",
        {"rooms/flur/hue_scenes": {"red": "Red"}, "ids/hue_scenes/Flur/Red": scene},
    )
    lamp = lamp_id(config, "flur", "flurlicht")
    room = {"rid": str(config.rooms["flur"].settings.hue_room), "rtype": "room"}
    action = {"target": {"rid": lamp, "rtype": "light"}, "action": {"on": {"on": True}}}
    reads: list[str] = []
    release = asyncio.Event()

    async def respond(request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET":
            reads.append(request.url.path)
            await asyncio.wait_for(release.wait(), 5)
            resource = {
                "id": scene,
                "metadata": {"name": "Red"},
                "group": room,
                "actions": [action],
            }
            return httpx2.Response(200, json={"data": [resource], "errors": []})
        return httpx2.Response(200, json={"data": [{"rid": scene, "rtype": "scene"}]})

    bridge = FakeBridge(respond)
    async with bridge.follow(config, virtual_clock(), lambda *_: None) as lights:
        recalling = asyncio.create_task(lights.apply("flur", ApplyScene("red")))
        await until(lambda: len(reads) == 1)
        bridge.report("scene", scene, actions=[action])
        await bridge.settle()
        release.set()
        await asyncio.wait_for(recalling, 5)
        await lights.apply("flur", ApplyScene("red"))
        assert len(reads) == 2


@pytest.fixture
def sunset_bridge(hallway_with_scene: Config) -> FakeBridge:
    room = hallway_with_scene.rooms["hallway"].settings
    bridge = FakeBridge()
    bridge.inventory["scene"] = [
        {
            "id": str(room.hue_scenes["red"]),
            "metadata": {"name": "Abendrot"},
            "group": {"rid": str(room.hue_room), "rtype": "room"},
            "actions": [
                {
                    "target": {"rid": str(room.lamps[name].hue), "rtype": "light"},
                    "action": {
                        "on": {"on": True},
                        "dimming": {"brightness": level},
                        "color": {"xy": {"x": 0.62, "y": 0.31}},
                    },
                }
                for name, level in (("ceiling", 80), ("wall", 40))
            ],
        }
    ]
    return bridge


async def test_relative_scene_reuses_the_original_and_preserves_manual_choices(
    hallway_with_scene: Config, sunset_bridge: FakeBridge
) -> None:
    bridge = sunset_bridge
    ceiling = lamp_id(hallway_with_scene, "hallway", "ceiling")
    wall = lamp_id(hallway_with_scene, "hallway", "wall")
    events = []
    async with bridge.follow(
        hallway_with_scene, virtual_clock(), lambda _, event: events.append(event)
    ) as lights:
        await lights.apply("hallway", ApplyScene("half", 2))
        targets = dict(bridge.writes)
        assert targets[ceiling]["dimming"] == {"brightness": 40}
        assert targets[wall] == {
            "on": {"on": True},
            "dimming": {"brightness": 20},
            "color": {"xy": {"x": 0.62, "y": 0.31}},
            "dynamics": {"duration": 2000},
        }
        bridge.report("light", wall, dimming={"brightness": 20})
        await bridge.settle()
        assert events == []
        bridge.writes.clear()
        await lights.apply("hallway", ApplyScene("movie"))
        movie = dict(bridge.writes)
        assert movie[ceiling]["on"] == {"on": False}
        assert movie[wall]["dimming"] == {"brightness": 8}
        bridge.writes.clear()
        await lights.apply(
            "hallway", ApplyScene("half", protected=frozenset({ceiling}))
        )
        assert [key for key, _ in bridge.writes] == [wall]
        assert bridge.writes[0][1]["dimming"] == {"brightness": 20}


@pytest.mark.parametrize(
    ("name", "action", "level"),
    [("moving", "dynamic_palette", 35), ("fixed", "active", 30)],
)
async def test_native_brightness_and_dynamic_recall(
    hallway_with_scene: Config,
    sunset_bridge: FakeBridge,
    name: str,
    action: str,
    level: int,
) -> None:
    bridge = sunset_bridge
    scene = str(hallway_with_scene.rooms["hallway"].settings.hue_scenes["red"])
    async with bridge.follow(
        hallway_with_scene, virtual_clock(), lambda *_: None
    ) as lights:
        await lights.apply("hallway", ApplyScene(name, 1.5))
        assert bridge.writes == [
            (
                scene,
                {
                    "recall": {
                        "action": action,
                        "duration": 1500,
                        "dimming": {"brightness": level},
                    }
                },
            )
        ]
        wall = lamp_id(hallway_with_scene, "hallway", "wall")
        await lights.apply("hallway", ApplyScene(name, only=frozenset({wall})))
        assert bridge.writes[-1][0] == wall
        assert bridge.writes[-1][1]["dimming"] == {"brightness": level}


async def test_palette_motion_is_not_a_manual_change_but_a_dimmer_is(
    hallway_with_scene: Config, sunset_bridge: FakeBridge
) -> None:
    bridge = sunset_bridge
    clock = virtual_clock()
    wall = lamp_id(hallway_with_scene, "hallway", "wall")
    events = []
    async with bridge.follow(
        hallway_with_scene, clock, lambda _, event: events.append(event)
    ) as lights:
        await lights.apply("hallway", ApplyScene("moving"))
        clock.seconds += 15
        bridge.report(
            "light",
            wall,
            color={"xy": {"x": 0.3, "y": 0.4}},
            dynamics={"status": "dynamic_palette"},
        )
        await bridge.settle()
        assert events == []
        bridge.report(
            "light",
            wall,
            dimming={"brightness": 70},
            dynamics={"status": "dynamic_palette"},
        )
        await bridge.settle()
        assert events == [
            ManualLightChangeEvent(
                on=True, light=wall, properties=frozenset({"brightness"})
            )
        ]


async def test_daylight_scales_scene_brightness_without_changing_color(
    sunset_bridge: FakeBridge,
) -> None:
    config = example(
        "adaptive",
        {
            "rooms/studio/hue_room": "Studio",
            "ids/hue_rooms/Studio": "00000000-0000-4000-8000-000000000030",
            "rooms/studio/hue_scenes": {"red": "Abendrot"},
            "ids/hue_scenes/Studio/Abendrot": "00000000-0000-4000-8000-000000000020",
            "ids/hue_lamps/Studio Strip": "00000000-0000-4000-8000-000000000010",
            "rooms/studio/schedule/day": None,
            "rooms/studio/light/day": {
                "base": "red",
                "brightness_factor": 0.5,
                "adaptive": True,
            },
        },
    )
    plan = config.rooms["studio"].policy.rules.adaptive
    assert plan is not None
    assert "red" in plan.exempt_scenes and "light.day" not in plan.exempt_scenes
    async with sunset_bridge.follow(config, virtual_clock(), lambda *_: None) as lights:
        await lights.apply("studio", ApplyScene("light.day", levels=Levels(50, 4500)))
        reading = dict(sunset_bridge.writes)[lamp_id(config, "studio", "reading")]
        assert reading["dimming"] == {"brightness": 20}
        assert reading["color"] == {"xy": {"x": 0.62, "y": 0.31}}
        assert "color_temperature" not in reading
