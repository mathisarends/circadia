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
from circadia.config import load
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
