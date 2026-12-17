from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi_canon import export_contracts
from fastapi_canon.integrations.websockets.testing import RpcTestClient, RpcTestError
from hue_bridge import FakeBridge, until
from z2mify.testing import FakeZ2M, binary

from circadia.domain import ScheduledChange, SensorReportEvent
from circadia.status import LampReport, RoomStatus
from server.app import SESSION_PATH, create_app
from server.application.home_view import HomeView
from server.infrastructure.di import ApiOptions

CONFIG = Path("config/circadia.yaml")
CONFIG_FILE = CONFIG.absolute()  # For tests that leave the working directory.
BERLIN = ZoneInfo("Europe/Berlin")
HALLWAY_LAMP = "00000000-0000-4000-8000-000000000001"  # The hallway's ceiling lamp.
HALLWAY_DOOR = "0x0000000000000001"  # The hallway's motion sensor.
HALLWAY = {
    "id": "hallway",
    "name": "Flur",
    "corridor": True,
    "outline": [{"x": 0, "y": 0}, {"x": 1.5, "y": 0}, {"x": 1.5, "y": 4}, {"x": 0, "y": 4}],
    "devices": [
        {"kind": "lamp", "id": "ceiling", "x": 0.75, "y": 2, "z": 2.4},
        {"kind": "sensor", "id": "door", "x": 0.2, "y": 3.8, "z": 2.2, "facing": 180},
    ],
}
# How the server returns HALLWAY, with every default filled in.
HALLWAY_SAVED = {
    **HALLWAY,
    "outline": [
        {"x": 0.0, "y": 0.0},
        {"x": 1.5, "y": 0.0},
        {"x": 1.5, "y": 4.0},
        {"x": 0.0, "y": 4.0},
    ],
    "devices": [
        {
            "kind": "lamp",
            "id": "ceiling",
            "x": 0.75,
            "y": 2.0,
            "z": 2.4,
            "facing": 0.0,
            "fixture": "ceiling",
        },
        {"kind": "sensor", "id": "door", "x": 0.2, "y": 3.8, "z": 2.2, "facing": 180.0},
    ],
    "extra": False,
}
STORAGE = {
    "id": "storage",
    "name": "Abstellkammer",
    "outline": [{"x": 1.5, "y": 0}, {"x": 3, "y": 0}, {"x": 3, "y": 1}],
    "extra": True,
}


def app(tmp_path: Path) -> FastAPI:
    options = ApiOptions(config=CONFIG, floorplan=tmp_path / "floorplan.yaml", offline=True)
    return create_app(options)


@asynccontextmanager
async def session(api: FastAPI) -> AsyncGenerator[RpcTestClient]:
    async with RpcTestClient(api, SESSION_PATH) as rpc:
        yield rpc


@asynccontextmanager
async def running(tmp_path: Path) -> AsyncGenerator[FastAPI]:
    api = app(tmp_path)
    async with api.router.lifespan_context(api):
        yield api


async def follow(rpc: RpcTestClient) -> str:
    """Open the feed for one screen and return the id of its stream."""
    opened = await rpc.request("home.changed.open")
    return opened["streamId"]


async def next_change(rpc: RpcTestClient, stream: str) -> dict[str, Any]:
    method, message = await rpc.next_notification(timeout_seconds=5)
    assert (method, message["streamId"]) == ("home.changed", stream)
    return message["payload"]


async def rejected(rpc: RpcTestClient, method: str, params: dict[str, object]) -> RpcTestError:
    with pytest.raises(RpcTestError) as caught:
        await rpc.request(method, params)
    return caught.value


async def test_a_screen_starts_from_the_snapshot_of_the_configured_home(tmp_path: Path) -> None:
    async with running(tmp_path) as api, session(api) as rpc:
        snapshot = await rpc.request("home.snapshot")

    assert snapshot["seq"] == 0
    assert snapshot["floorplan"] == []
    assert [room["id"] for room in snapshot["rooms"]] == ["hallway", "study", "kitchen"]
    study = snapshot["rooms"][1]
    assert study["name"] == "Study"
    assert study["lamps"] == [
        {
            "id": "desk",
            "status": {
                "on": None,
                "brightness": None,
                "kelvin": None,
                "color": None,
                "reachable": True,
            },
        }
    ]
    assert [(sensor["id"], sensor["detects"]) for sensor in study["sensors"]] == [
        ("chair", "presence"),
        ("door", "motion"),
    ]
    assert "bright" in study["scenes"]
    assert study["status"] is None


async def test_a_floorplan_change_reaches_every_screen(tmp_path: Path) -> None:
    async with running(tmp_path) as api, session(api) as phone, session(api) as laptop:
        # A screen opens the feed first and then reads the snapshot.
        feeds = [(phone, await follow(phone)), (laptop, await follow(laptop))]
        await laptop.request("home.snapshot")
        assert await phone.request("floorplan.put_room", HALLWAY) == HALLWAY_SAVED
        shown = [await next_change(screen, feed) for screen, feed in feeds]
        await phone.request("floorplan.remove_room", {"room": "hallway"})
        removed = [await next_change(screen, feed) for screen, feed in feeds]
        snapshot = await laptop.request("home.snapshot")

    assert shown == [{"type": "floorplan", "seq": 1, "room": HALLWAY_SAVED}] * 2
    assert removed == [{"type": "floorplan_removed", "seq": 2, "room": "hallway"}] * 2
    assert (snapshot["seq"], snapshot["floorplan"]) == (2, [])


async def test_a_screen_gets_changes_only_while_its_feed_is_open(tmp_path: Path) -> None:
    async with running(tmp_path) as api, session(api) as rpc:
        await rpc.request("floorplan.put_room", HALLWAY)
        first = await follow(rpc)
        await rpc.request("floorplan.remove_room", {"room": "hallway"})
        seen = await next_change(rpc, first)
        await rpc.request("home.changed.cancel", {"streamId": first})
        await rpc.request("floorplan.put_room", HALLWAY)
        second = await follow(rpc)
        await rpc.request("floorplan.remove_room", {"room": "hallway"})
        resumed = await next_change(rpc, second)

    # The numbers show what the screen missed before and between its feeds.
    assert (seen["seq"], resumed["seq"]) == (2, 4)


async def test_lamps_sensors_and_rooms_reach_every_screen_live(tmp_path: Path) -> None:
    occupied = RoomStatus(
        reason="occupied",
        occupied=True,
        scene="bright",
        active_sensors=("chair",),
        unreachable_lamps=frozenset({"desk"}),
        next_change=ScheduledChange(datetime(2026, 12, 16, 23, tzinfo=BERLIN), "dim"),
    )
    async with running(tmp_path) as api, session(api) as rpc:
        feed = await follow(rpc)
        await rpc.request("home.snapshot")
        # The live sources report into the one view that every screen follows.
        view = await api.state.dishka_container.get(HomeView)
        view.report_lamp("study", "desk", LampReport(on=True, brightness=60.0, kelvin=2700))
        view.report_sensor("study", SensorReportEvent("chair", active=True, lux=12.0))
        view.report_room("study", occupied)
        changes = [await next_change(rpc, feed) for _ in range(4)]
        snapshot = await rpc.request("home.snapshot")

    lamp, sensor, room, unreachable = changes
    assert lamp == {
        "type": "lamp",
        "seq": 1,
        "room": "study",
        "lamp": "desk",
        "status": {
            "on": True,
            "brightness": 60.0,
            "kelvin": 2700,
            "color": None,
            "reachable": True,
        },
    }
    assert (sensor["type"], sensor["seq"], sensor["sensor"]) == ("sensor", 2, "chair")
    assert (sensor["status"]["active"], sensor["status"]["lux"]) == (True, 12.0)
    assert sensor["status"]["reported_at"] is not None
    assert (room["type"], room["seq"], room["status"]["reason"]) == ("room", 3, "occupied")
    assert room["status"]["active_sensors"] == ["chair"]
    assert room["status"]["unreachable_lamps"] == ["desk"]
    assert room["status"]["next_change"] == {"at": "2026-12-16T23:00:00+01:00", "scene": "dim"}
    assert (unreachable["seq"], unreachable["status"]["reachable"]) == (4, False)
    study = snapshot["rooms"][1]
    assert snapshot["seq"] == 4
    assert study["lamps"][0]["status"]["kelvin"] == 2700
    assert study["status"]["scene"] == "bright"


async def test_the_floorplan_outlives_the_server(tmp_path: Path) -> None:
    async with running(tmp_path) as api, session(api) as rpc:
        plan = await rpc.request("floorplan.replace", {"rooms": [STORAGE, HALLWAY]})

    saved = yaml.safe_load((tmp_path / "floorplan.yaml").read_text(encoding="utf-8"))
    async with running(tmp_path) as api, session(api) as rpc:
        snapshot = await rpc.request("home.snapshot")

    assert [room["id"] for room in plan] == ["storage", "hallway"]
    assert list(saved["rooms"]) == ["storage", "hallway"]
    assert snapshot["floorplan"] == plan


@pytest.mark.parametrize(
    ("method", "params", "reason"),
    [
        (
            "floorplan.put_room",
            {**HALLWAY, "devices": [{"kind": "lamp", "id": "desk", "x": 0, "y": 0, "z": 2}]},
            "hallway has no lamp desk.",
        ),
        ("floorplan.put_room", {**STORAGE, "id": "study"}, "study is a room of the configuration"),
        ("floorplan.replace", {"rooms": [HALLWAY, HALLWAY]}, "The plan names hallway twice."),
    ],
)
async def test_a_floorplan_the_home_cannot_have_is_rejected_with_a_reason(
    tmp_path: Path, method: str, params: dict[str, object], reason: str
) -> None:
    async with running(tmp_path) as api, session(api) as rpc:
        error = await rejected(rpc, method, params)
        snapshot = await rpc.request("home.snapshot")

    assert error.code == "floorplan_rejected"
    assert error.problem is not None
    assert reason in error.problem.model_dump()["reason"]
    assert (snapshot["seq"], snapshot["floorplan"]) == (0, [])


@pytest.mark.parametrize(
    ("method", "params", "code"),
    [
        ("rooms.turn_off", {"room": "cellar"}, "room_not_found"),
        ("rooms.apply_scene", {"room": "study", "scene": "disco"}, "scene_not_found"),
        ("rooms.set_mode", {"room": "study", "mode": "movie"}, "mode_not_found"),
        ("rooms.pause", {"room": "hallway"}, "request_not_delivered"),
        ("rooms.resume", {"room": "hallway"}, "request_not_delivered"),
        ("rooms.set_mode", {"room": "study", "mode": None}, "request_not_delivered"),
    ],
)
async def test_room_requests_say_why_they_were_not_sent(
    tmp_path: Path, method: str, params: dict[str, object], code: str
) -> None:
    async with running(tmp_path) as api, session(api) as rpc:
        error = await rejected(rpc, method, params)

    assert error.code == code


async def test_a_preview_simulates_every_room_without_touching_a_lamp(tmp_path: Path) -> None:
    params = {"minute": 21 * 60 + 30, "lux": 5, "occupied": True, "day": "2026-12-16"}
    async with running(tmp_path) as api, session(api) as rpc:
        simulation = await rpc.request("preview.simulate", params)
        snapshot = await rpc.request("home.snapshot")

    assert simulation["day"] == "2026-12-16"
    assert simulation["timezone"] == "Europe/Berlin"
    assert [room["room"] for room in simulation["rooms"]] == ["hallway", "study", "kitchen"]
    assert {room["reason"] for room in simulation["rooms"]} == {"occupied"}
    assert snapshot["seq"] == 0


async def test_a_preview_refuses_a_minute_outside_the_day(tmp_path: Path) -> None:
    async with running(tmp_path) as api, session(api) as rpc:
        error = await rejected(
            rpc, "preview.simulate", {"minute": 1440, "lux": 5, "occupied": True}
        )

    assert error.rpc_code == -32602


async def test_without_broker_credentials_the_api_asks_for_them_or_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = ApiOptions(config=CONFIG_FILE, floorplan=tmp_path / "floorplan.yaml")
    # Without a .env file in the working directory.
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MQTT_USERNAME", raising=False)
    monkeypatch.delenv("MQTT_PASSWORD", raising=False)
    api = create_app(options)

    with pytest.raises(ValueError, match="Set MQTT_USERNAME and MQTT_PASSWORD"):
        async with api.router.lifespan_context(api):
            pass


def test_health_answers_over_http(tmp_path: Path) -> None:
    with TestClient(app(tmp_path)) as http:
        response = http.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_the_contract_lists_every_method_and_the_feed(tmp_path: Path) -> None:
    document = export_contracts(app(tmp_path), kinds=("openrpc",)).openrpc
    assert document is not None

    assert [method["name"] for method in document["methods"]] == [
        "home.snapshot",
        "floorplan.put_room",
        "floorplan.remove_room",
        "floorplan.replace",
        "rooms.apply_scene",
        "rooms.turn_off",
        "rooms.pause",
        "rooms.resume",
        "rooms.set_mode",
        "preview.simulate",
        "history.events",
        "history.snapshot",
        "history.explain",
        "history.statistics",
    ]
    assert [feed["name"] for feed in document["x-rpc-streams"]] == ["home.changed"]


class BrokenBroker:
    """An MQTT client that fails with a bug instead of a connection error."""

    def __call__(self, *_args: object, **_options: object) -> "BrokenBroker":
        return self

    async def __aenter__(self) -> "BrokenBroker":
        raise RuntimeError("a bug in the room client")

    async def __aexit__(self, *_exc: object) -> None:
        return None


async def test_the_live_sources_feed_the_screens_and_a_crash_is_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    bridge = FakeBridge()
    bridge.inventory["light"] = [
        {
            "id": HALLWAY_LAMP,
            "owner": {"rid": HALLWAY_LAMP, "rtype": "device"},
            "metadata": {"name": "Hallway Ceiling"},
            "on": {"on": True},
            "dimming": {"brightness": 50.0},
        }
    ]
    zigbee = FakeZ2M()
    zigbee.add_device("pir", ieee=HALLWAY_DOOR, exposes=[binary("occupancy")])
    zigbee.publish("zigbee2mqtt/pir/availability", b'{"state":"online"}', retain=True)
    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    monkeypatch.setattr("server.infrastructure.di.open_bridge", lambda: bridge.hue)
    monkeypatch.setattr("server.infrastructure.di.sensor_transport", lambda _settings: zigbee)
    monkeypatch.setattr("circadia.adapters.mqtt.aiomqtt.Client", BrokenBroker())
    api = create_app(ApiOptions(config=CONFIG, floorplan=tmp_path / "floorplan.yaml"))

    async with api.router.lifespan_context(api), session(api) as rpc:
        view = await api.state.dishka_container.get(HomeView)

        def arrived() -> bool:
            hallway = view.snapshot().rooms[0]
            return hallway.lamps["ceiling"].on is True and hallway.sensors["door"].online is True

        await until(arrived)
        snapshot = await rpc.request("home.snapshot")

    hallway = snapshot["rooms"][0]
    assert hallway["lamps"][0]["status"]["brightness"] == 50.0
    assert hallway["sensors"][0]["status"]["online"] is True
    assert "A live source stopped" in caplog.text
    assert "a bug in the room client" in caplog.text


def test_the_built_dashboard_is_served_next_to_the_api(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Circadia</h1>", encoding="utf-8")
    options = ApiOptions(
        config=CONFIG, floorplan=tmp_path / "floorplan.yaml", assets=tmp_path, offline=True
    )

    with TestClient(create_app(options)) as http:
        page = http.get("/")
        health = http.get("/api/health")

    assert page.text == "<h1>Circadia</h1>"
    assert health.json() == {"status": "ok"}
