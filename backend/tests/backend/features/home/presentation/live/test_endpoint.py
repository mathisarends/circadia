from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi_canon import Composition
from fastapi_canon.websockets.testing import CallFailed, HandshakeRejected, WebSocketTestClient

from backend.features.home.feature import feature

_CEILING_LAMP = "00000000-0000-4000-8000-000000000001"
_DOOR_SENSOR = "0x0000000000000002"

type _Event = dict[str, Any]


@pytest.fixture
async def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FastAPI]:
    monkeypatch.setenv("BACKEND_HOME_DIRECTORY", str(tmp_path))
    app = Composition(features=[feature]).build(FastAPI())
    async with app.router.lifespan_context(app):
        yield app


async def _next(screen: WebSocketTestClient, event_type: str) -> _Event:
    while True:
        _, message = await screen.next_notification(timeout_seconds=5)
        if message["payload"].get("type") == event_type:
            return message["payload"]


async def _open_snapshot(screen: WebSocketTestClient) -> _Event:
    await screen.request("home.watch.open")
    return await _next(screen, "snapshot")


def _room(home: _Event, room_id: str) -> _Event:
    return next(room for room in home["rooms"] if room["id"] == room_id)


async def test_a_saved_room_reaches_every_screen(app: FastAPI) -> None:
    async with (
        WebSocketTestClient(app, "/live") as here,
        WebSocketTestClient(app, "/live") as there,
    ):
        hallway = _room((await _open_snapshot(here))["home"], "flur")
        await _open_snapshot(there)

        saved = await here.request("home.change", {"rooms": {"flur": {**hallway, "name": "Diele"}}})

        assert _room(saved, "flur")["name"] == "Diele"

        for screen in (here, there):
            changed = await _next(screen, "home")
            assert changed["home"] == saved


async def test_a_rejected_change_says_why(app: FastAPI) -> None:
    async with WebSocketTestClient(app, "/live") as screen:
        home = (await _open_snapshot(screen))["home"]
        hallway, office = _room(home, "flur"), _room(home, "arbeitszimmer")
        foreign = {**hallway, "lamps": office["lamps"]}

        with pytest.raises(CallFailed, match="Home rejected") as failure:
            await screen.request("home.change", {"rooms": {"flur": foreign}})

    assert failure.value.problem is not None
    assert failure.value.code == "home_rejected"
    assert (failure.value.problem.model_extra or {})["reason"].startswith("Each device needs")


async def test_a_preview_reaches_the_lamps_until_the_screen_leaves(app: FastAPI) -> None:
    light = {"brightness": 7, "warmth": 93}
    async with WebSocketTestClient(app, "/live") as watcher:
        await _open_snapshot(watcher)
        async with WebSocketTestClient(app, "/live") as screen:
            show = {"room_id": "arbeitszimmer", "lights": {_CEILING_LAMP: light}}
            with pytest.raises(CallFailed, match="Preview not held"):
                await screen.request("preview.show", show)
            await screen.request("preview.hold.open", {"room_id": "arbeitszimmer"})
            await screen.next_notification(timeout_seconds=5)

            await screen.request("preview.show", show)

            shown = await _next(watcher, "lamp")
            while shown["lamp"]["light"] != light:
                shown = await _next(watcher, "lamp")
            assert shown["lamp"] == {"id": _CEILING_LAMP, "isOn": True, "light": light}

        given_back = await _next(watcher, "lamp")
        assert given_back["lamp"]["light"] != light


async def test_motion_and_switches_from_outside_are_reported(app: FastAPI) -> None:
    http = TestClient(app)
    async with WebSocketTestClient(app, "/live") as screen:
        await _open_snapshot(screen)

        assert http.post(f"/simulation/sensors/{_DOOR_SENSOR}/motion").status_code == 204
        sensor = await _next(screen, "sensor")
        while not sensor["sensor"]["isActive"] or sensor["sensor"]["id"] != _DOOR_SENSOR:
            sensor = await _next(screen, "sensor")
        assert sensor["sensor"] == {"id": _DOOR_SENSOR, "isActive": True, "battery": 12}

        switched = http.put(f"/simulation/lamps/{_CEILING_LAMP}", json={"isOn": False})
        assert switched.status_code == 204
        lamp = await _next(screen, "lamp")
        while lamp["lamp"]["id"] != _CEILING_LAMP or lamp["lamp"]["isOn"]:
            lamp = await _next(screen, "lamp")


async def test_other_websites_cannot_connect(app: FastAPI) -> None:
    client = WebSocketTestClient(app, "/live", headers={"Origin": "https://other.example"})

    with pytest.raises(HandshakeRejected) as rejection:
        async with client:
            pass

    assert rejection.value.status_code == 403
