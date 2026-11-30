import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from hueify import Hueify
from hueify.models import LightEvent, ResourceType

from circadia.adapters.hue import HueLights
from circadia.application import LightUnavailable
from circadia.config import Config, load
from circadia.domain import ApplyScene, ManualLightChangeEvent, TurnOff


async def test_rest_command_and_own_vs_manual_stream_updates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load(Path("config/circadia.yaml"))
    light = str(config.rooms["hallway"].light)
    writes: list[bytes] = []
    changes: list[tuple[str, ManualLightChangeEvent]] = []
    callbacks: list[Callable[[LightEvent], Awaitable[None]]] = []
    now = 0.0
    monkeypatch.setattr("circadia.adapters.hue.time", SimpleNamespace(monotonic=lambda: now))

    async def send(
        _client: httpx.AsyncClient, request: httpx.Request, **_options: object
    ) -> httpx.Response:
        assert request.method == "PUT" and request.url.path.endswith("/light/" + light)
        writes.append(request.content)
        return httpx.Response(
            200, json={"data": [{"rid": light, "rtype": "light"}], "errors": []}, request=request
        )

    async def manual(room: str, event: ManualLightChangeEvent) -> None:
        changes.append((room, event))

    def subscribe(kind: ResourceType, callback: Callable[[LightEvent], Awaitable[None]]) -> None:
        assert kind == ResourceType.LIGHT
        callbacks.append(callback)

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        lights = HueLights(hue, config)
        with pytest.raises(LightUnavailable):
            await lights.apply("hallway", ApplyScene("day"))
        monkeypatch.setattr(type(hue.events), "connected", True)
        monkeypatch.setattr(httpx.AsyncClient, "send", send)
        monkeypatch.setattr(hue, "on", subscribe)
        lights.listen(manual)
        await lights.apply("hallway", ApplyScene("day"))
        assert len(writes) == 1
        update = json.loads(writes[0])
        assert update["color_temperature"]["mirek"] == 222
        assert update["dimming"]["brightness"] == 85 and update["on"]["on"] is True
        for brightness in [84.8, 42]:
            await callbacks[0](
                LightEvent.model_validate({"id": light, "dimming": {"brightness": brightness}})
            )
        assert changes == [("hallway", ManualLightChangeEvent())]
        await lights.apply("hallway", TurnOff())
        assert json.loads(writes[1])["on"] == {"on": False}
        off_update = LightEvent.model_validate({"id": light, "on": {"on": False}})
        await callbacks[0](off_update)
        assert changes == [("hallway", ManualLightChangeEvent())]
        now = 4
        await callbacks[0](off_update)
        assert changes == [
            ("hallway", ManualLightChangeEvent()),
            ("hallway", ManualLightChangeEvent(on=False)),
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
        _client: httpx.AsyncClient, request: httpx.Request, **_options: object
    ) -> httpx.Response:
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
        else:
            await callbacks[0](LightEvent.model_validate({"id": light, **red}))
            await callbacks[0](LightEvent.model_validate({"id": second_light, **dim}))
            resource = {"rid": scene_id, "rtype": "scene"}
        return httpx.Response(200, json={"data": [resource], "errors": []}, request=request)

    async def manual(room: str, event: ManualLightChangeEvent) -> None:
        assert room == "hallway"
        feedback.append(event)

    def subscribe(kind: ResourceType, callback: Callable[[LightEvent], Awaitable[None]]) -> None:
        assert kind == ResourceType.LIGHT
        callbacks.append(callback)

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        monkeypatch.setattr(type(hue.events), "connected", True)
        monkeypatch.setattr(httpx.AsyncClient, "send", send)
        monkeypatch.setattr(hue, "on", subscribe)
        lights = HueLights(hue, config)
        lights.listen(manual)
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
            assert feedback == [ManualLightChangeEvent(on=True)]
