import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2
import pytest
from hueify import Hueify
from hueify.models import LightEvent, ResourceType, ZigbeeConnectivityEvent
from hueify.sse import EventBus, StreamConnection

from circadia.adapters.hue import HueLights, connect_hue
from circadia.application import LightUnavailable
from circadia.config import Config, load
from circadia.domain import (
    ApplyScene,
    LightAvailabilityEvent,
    ManualLightChangeEvent,
    RestoreManual,
    TurnOff,
)
from circadia.simulation import VirtualClock


def virtual_clock() -> VirtualClock:
    return VirtualClock(datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo("Europe/Berlin"))


async def no_stream() -> None:
    """Leave the event stream of the bridge closed."""


@pytest.mark.parametrize("manual", [{"on": {"on": False}}, {"dimming": {"brightness": 82}}])
async def test_phase_fade_accepts_progress_but_keeps_manual_off_and_dimming(
    monkeypatch: pytest.MonkeyPatch, manual: dict[str, object]
) -> None:
    config = load(Path("config/ambient.yaml"))
    lamp = str(config.lights["stehlampe"])
    ceiling = str(config.lights["decke"])
    events = EventBus()
    clock = virtual_clock()
    writes: dict[str, bytes] = {}
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        light = request.url.path.split("/")[-1]
        writes[light] = request.content
        return httpx2.Response(
            200, json={"data": [{"rid": light, "rtype": "light"}], "errors": []}, request=request
        )

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        monkeypatch.setattr(httpx2.AsyncClient, "send", send)
        monkeypatch.setattr(type(hue.events), "connected", True)
        monkeypatch.setattr(hue.events, "on", events.on)
        monkeypatch.setattr(hue, "start_stream", no_stream)
        lights = HueLights(hue, config, clock)
        await lights.start(lambda _room, event: reports.append(event))
        await lights.apply("wohnzimmer", ApplyScene("hell"))
        await lights.apply("wohnzimmer", ApplyScene("abendrot", 900))
        clock.seconds += 450
        halfway = {"dimming": {"brightness": 60}, "color_temperature": {"mirek": 334}}
        await events.dispatch(LightEvent.model_validate({"id": lamp, **halfway}))
        await events.dispatch(
            LightEvent.model_validate({"id": ceiling, "dimming": {"brightness": 42.5}})
        )
        assert not reports
        await events.dispatch(LightEvent.model_validate({"id": lamp, **manual}))
        # The TV light is still on when only the floor lamp is switched off.
        prop = "brightness" if "dimming" in manual else "power"
        assert reports == [ManualLightChangeEvent(True, lamp, frozenset({prop}))]
        writes.clear()
        await lights.apply("wohnzimmer", ApplyScene("hell", protected=frozenset({lamp})))
        assert set(writes) == {ceiling, str(config.lights["tv_licht"])}
        if "dimming" in manual:
            writes.clear()
            await lights.apply("wohnzimmer", RestoreManual(frozenset({lamp})))
            restored = json.loads(writes[lamp])
            assert restored["dimming"] == manual["dimming"]
            assert restored["color_temperature"]["mirek"] == 417


async def test_restoring_partial_manual_adjustments_targets_only_the_returned_lamp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load(Path("config/ambient.yaml"))
    lamp = str(config.lights["stehlampe"])
    events = EventBus()
    writes: list[bytes] = []
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        assert request.method == "PUT" and request.url.path.endswith("/light/" + lamp)
        writes.append(request.content)
        return httpx2.Response(
            200, json={"data": [{"rid": lamp, "rtype": "light"}], "errors": []}, request=request
        )

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        monkeypatch.setattr(httpx2.AsyncClient, "send", send)
        monkeypatch.setattr(type(hue.events), "connected", True)
        monkeypatch.setattr(hue.events, "on", events.on)
        monkeypatch.setattr(hue, "start_stream", no_stream)
        lights = HueLights(hue, config, virtual_clock())
        await lights.start(lambda _room, event: reports.append(event))
        for update in [
            {"on": {"on": True}, "color_temperature": {"mirek": 300}},
            {"dimming": {"brightness": 88}},
            {"color": {"xy": {"x": 0.41, "y": 0.39}}},
        ]:
            await events.dispatch(LightEvent.model_validate({"id": lamp, **update}))
        restore = RestoreManual(frozenset({lamp}), 0.2)
        assert await lights.apply("wohnzimmer", restore) is True
        desired = {
            "on": {"on": True},
            "dimming": {"brightness": 88},
            "color": {"xy": {"x": 0.41, "y": 0.39}},
            "dynamics": {"duration": 200},
        }
        assert [json.loads(data) for data in writes] == [desired]
        await events.dispatch(LightEvent.model_validate({"id": lamp, **desired}))
        assert len(reports) == 3


async def test_hue_distinguishes_smart_off_from_lamp_power_loss_and_stream_gaps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load(Path("config/ambient.yaml"))
    room = "wohnzimmer"
    lamp = str(config.lights["stehlampe"])
    owner = {"rid": "00000000-0000-4000-8000-000000000050", "rtype": "device"}
    link = "00000000-0000-4000-8000-000000000051"
    clock = virtual_clock()
    status = "connected"
    brightness = 45
    reports: list[tuple[str, ManualLightChangeEvent | LightAvailabilityEvent]] = []
    events = EventBus()
    connection = StreamConnection()

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        assert request.method == "GET"
        if request.url.path.endswith("/light"):
            result = []
            for index, key in enumerate(config.lights_for(room)):
                device = owner if str(key) == lamp else {"rid": str(key), "rtype": "device"}
                result.append(
                    {
                        "id": str(key),
                        "owner": device,
                        "metadata": {"name": str(index)},
                        "on": {"on": str(key) == lamp},
                        "dimming": {"brightness": brightness},
                    }
                )
        else:
            assert request.url.path.endswith("/zigbee_connectivity")
            result = [{"id": link, "owner": owner, "status": status}]
        return httpx2.Response(200, json={"data": result, "errors": []}, request=request)

    def observe(name: str, event: ManualLightChangeEvent | LightAvailabilityEvent) -> None:
        reports.append((name, event))

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        monkeypatch.setattr(httpx2.AsyncClient, "send", send)
        monkeypatch.setattr(hue.events, "on", events.on)
        monkeypatch.setattr(hue, "on_connection_change", connection.on_change)
        monkeypatch.setattr(hue, "start_stream", connection.opened)
        lights = HueLights(hue, config, clock)
        await lights.start(observe)
        assert reports == []
        await connection.closed()
        brightness = 70
        await connection.opened()
        assert reports == [(room, ManualLightChangeEvent(True, lamp, frozenset({"brightness"})))]
        reports.clear()
        off = LightEvent.model_validate({"id": lamp, "on": {"on": False}})
        await events.dispatch(off)
        off_change = ManualLightChangeEvent(False, lamp, frozenset({"power"}))
        assert reports == [(room, off_change)]
        reports.clear()
        for value in ("connectivity_issue", "connectivity_issue", "connected", "connected"):
            event = ZigbeeConnectivityEvent.model_validate({"id": link, "status": value})
            await events.dispatch(event)
            await events.dispatch(LightEvent.model_validate({"id": lamp, "on": {"on": True}}))
        assert reports == [
            (room, LightAvailabilityEvent(lamp, False)),
            (room, LightAvailabilityEvent(lamp, True)),
        ]
        clock.seconds += 2
        await events.dispatch(off)
        assert reports[-1] == (room, off_change)
        reports.clear()
        await connection.closed()
        await connection.opened()
        assert reports == [(room, ManualLightChangeEvent(True, lamp, frozenset({"power"})))]
        for value in ("connectivity_issue", "connected"):
            status = value
            await connection.closed()
            await connection.opened()
        assert reports[-2:] == [
            (room, LightAvailabilityEvent(lamp, False)),
            (room, LightAvailabilityEvent(lamp, True)),
        ]


async def test_per_lamp_scene_starts_together_and_uses_hue_milliseconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load(Path("config/ambient.yaml"))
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
            200, json={"data": [{"rid": light, "rtype": "light"}], "errors": []}, request=request
        )

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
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


async def test_rest_command_and_own_vs_manual_stream_updates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load(Path("config/circadia.yaml"))
    light = str(config.rooms["hallway"].light)
    writes: list[bytes] = []
    changes: list[tuple[str, ManualLightChangeEvent]] = []
    callbacks: list[Callable[[LightEvent], Awaitable[None]]] = []
    clock = virtual_clock()

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        assert request.method == "PUT" and request.url.path.endswith("/light/" + light)
        writes.append(request.content)
        return httpx2.Response(
            200, json={"data": [{"rid": light, "rtype": "light"}], "errors": []}, request=request
        )

    def manual(room: str, event: ManualLightChangeEvent | LightAvailabilityEvent) -> None:
        assert isinstance(event, ManualLightChangeEvent)
        changes.append((room, event))

    def subscribe(kind: ResourceType, callback: Callable[[LightEvent], Awaitable[None]]) -> None:
        assert kind == ResourceType.LIGHT
        callbacks.append(callback)

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        lights = HueLights(hue, config, clock)
        with pytest.raises(LightUnavailable):
            await lights.apply("hallway", ApplyScene("day"))
        monkeypatch.setattr(type(hue.events), "connected", True)
        monkeypatch.setattr(httpx2.AsyncClient, "send", send)
        monkeypatch.setattr(hue, "on", subscribe)
        monkeypatch.setattr(hue, "start_stream", no_stream)
        await lights.start(manual)
        await lights.apply("hallway", ApplyScene("day"))
        assert len(writes) == 1
        update = json.loads(writes[0])
        assert update["color_temperature"]["mirek"] == 222
        assert update["dimming"]["brightness"] == 85 and update["on"]["on"] is True
        for brightness in [84.8, 42]:
            await callbacks[0](
                LightEvent.model_validate({"id": light, "dimming": {"brightness": brightness}})
            )
        dim = ManualLightChangeEvent(True, light, frozenset({"brightness"}))
        assert changes == [("hallway", dim)]
        await lights.apply("hallway", TurnOff())
        assert json.loads(writes[1])["on"] == {"on": False}
        off_update = LightEvent.model_validate({"id": light, "on": {"on": False}})
        await callbacks[0](off_update)
        await callbacks[0](
            LightEvent.model_validate(
                {"id": light, "on": {"on": False}, "dimming": {"brightness": 42}}
            )
        )
        assert changes == [("hallway", dim)]
        clock.seconds = 4
        await callbacks[0](off_update)
        assert changes == [
            ("hallway", dim),
            ("hallway", ManualLightChangeEvent(False, light, frozenset({"power"}))),
        ]


@pytest.mark.parametrize("outside_room", [False, True])
async def test_native_scene_recall_and_colored_light_feedback(
    monkeypatch: pytest.MonkeyPatch, outside_room: bool
) -> None:
    data = load(Path("config/circadia.yaml")).model_dump()
    light = str(data["rooms"]["hallway"]["light"])
    second_light = "00000000-0000-4000-8000-000000000010"
    data["rooms"]["hallway"]["lights"] = [light, second_light]
    data["rooms"]["hallway"]["light"] = None
    scene_id = "00000000-0000-4000-8000-000000000020"
    data["scenes"]["red"] = {"hue_scene_id": scene_id}
    config = Config.model_validate(data)
    scene_path = f"/clip/v2/resource/scene/{scene_id}"
    red = {"color": {"xy": {"x": 0.62, "y": 0.31}}, "on": {"on": True}}
    dim = {"dimming": {"brightness": 20}, "on": {"on": True}}
    target = str(data["rooms"]["study"]["light"]) if outside_room else second_light
    feedback: list[ManualLightChangeEvent] = []
    callbacks: list[Callable[[LightEvent], Awaitable[None]]] = []
    requests: list[tuple[str, str, bytes]] = []

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        requests.append((request.method, request.url.path, request.content))
        if request.method == "GET":
            resource = {
                "id": scene_id,
                "metadata": {"name": "Abendrot"},
                "group": {"rid": scene_id, "rtype": "room"},
                "actions": [
                    {"target": {"rid": light, "rtype": "light"}, "action": red},
                    {"target": {"rid": target, "rtype": "light"}, "action": dim},
                ],
            }
        elif request.url.path == scene_path:
            await callbacks[0](LightEvent.model_validate({"id": light, **red}))
            await callbacks[0](LightEvent.model_validate({"id": second_light, **dim}))
            resource = {"rid": scene_id, "rtype": "scene"}
        else:
            resource = {"rid": light, "rtype": "light"}
        return httpx2.Response(200, json={"data": [resource], "errors": []}, request=request)

    def manual(room: str, event: ManualLightChangeEvent | LightAvailabilityEvent) -> None:
        assert isinstance(event, ManualLightChangeEvent)
        assert room == "hallway"
        feedback.append(event)

    def subscribe(kind: ResourceType, callback: Callable[[LightEvent], Awaitable[None]]) -> None:
        assert kind == ResourceType.LIGHT
        callbacks.append(callback)

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        monkeypatch.setattr(type(hue.events), "connected", True)
        monkeypatch.setattr(httpx2.AsyncClient, "send", send)
        monkeypatch.setattr(hue, "on", subscribe)
        monkeypatch.setattr(hue, "start_stream", no_stream)
        lights = HueLights(hue, config, virtual_clock())
        await lights.start(manual)
        if outside_room:
            with pytest.raises(LightUnavailable, match="assigned to this room"):
                await lights.apply("hallway", ApplyScene("red"))
            assert requests == [("GET", scene_path, b"")]
        else:
            assert await lights.apply("hallway", ApplyScene("red")) is True
            assert [(method, path) for method, path, _ in requests] == [
                ("GET", scene_path),
                ("PUT", scene_path),
            ]
            assert json.loads(requests[1][2]) == {"recall": {"action": "active", "duration": 0}}
            await callbacks[0](LightEvent.model_validate({"id": second_light, "on": {"on": False}}))
            assert feedback == [ManualLightChangeEvent(True, second_light, frozenset({"power"}))]
            requests.clear()
            await lights.apply("hallway", ApplyScene("red", 2, frozenset({second_light})))
            assert [(method, path) for method, path, _ in requests] == [
                ("GET", scene_path),
                ("PUT", f"/clip/v2/resource/light/{light}"),
            ]
            assert json.loads(requests[1][2]) == {**red, "dynamics": {"duration": 2000}}


@pytest.mark.parametrize("failure", ["rejected", "timeout"])
async def test_failed_write_is_reported_and_not_mistaken_for_an_echo(
    monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    config = load(Path("config/circadia.yaml"))
    light = str(config.rooms["hallway"].light)
    changes: list[ManualLightChangeEvent] = []
    callbacks: list[Callable[[LightEvent], Awaitable[None]]] = []

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        if failure == "timeout":
            raise httpx2.ReadTimeout("no answer", request=request)
        errors = [{"description": "device unreachable"}]
        return httpx2.Response(200, json={"data": [], "errors": errors}, request=request)

    def manual(_room: str, event: ManualLightChangeEvent | LightAvailabilityEvent) -> None:
        assert isinstance(event, ManualLightChangeEvent)
        changes.append(event)

    def subscribe(_kind: ResourceType, callback: Callable[[LightEvent], Awaitable[None]]) -> None:
        callbacks.append(callback)

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        monkeypatch.setattr(type(hue.events), "connected", True)
        monkeypatch.setattr(httpx2.AsyncClient, "send", send)
        monkeypatch.setattr(hue, "on", subscribe)
        monkeypatch.setattr(hue, "start_stream", no_stream)
        lights = HueLights(hue, config, virtual_clock())
        await lights.start(manual)
        with pytest.raises(LightUnavailable):
            await lights.apply("hallway", TurnOff())
        await callbacks[0](LightEvent.model_validate({"id": light, "on": {"on": False}}))
        assert changes == [ManualLightChangeEvent(False, light, frozenset({"power"}))]


async def test_scene_removed_by_a_reload_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    config = load(Path("config/circadia.yaml"))
    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        monkeypatch.setattr(type(hue.events), "connected", True)
        lights = HueLights(hue, config, virtual_clock())
        with pytest.raises(LightUnavailable, match="no longer configured"):
            await lights.apply("hallway", ApplyScene("removed"))


async def test_connecting_without_credentials_names_the_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in ("HUE_BRIDGE_IP", "HUE_APP_KEY"):
        monkeypatch.delenv(key, raising=False)
    config = load(Path("config/circadia.yaml"))
    with pytest.raises(ValueError, match="HUE_BRIDGE_IP and HUE_APP_KEY"):
        async with connect_hue(config, virtual_clock()):
            pytest.fail("Connected without credentials")
