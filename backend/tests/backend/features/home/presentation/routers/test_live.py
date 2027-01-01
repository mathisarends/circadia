from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi_canon import Application
from fastapi_canon.testing import WebSocketTestClient, running
from fastapi_canon.websockets.testing import (
    CallFailed,
    HandshakeRejected,
    MessageStream,
)
from httpx2 import ASGITransport, AsyncClient

from backend.env import feature as settings_feature
from backend.features.home.feature import feature

_CEILING_LAMP = "00000000-0000-4000-8000-000000000001"
_DOOR_SENSOR = "0x0000000000000002"

type _Event = dict[str, Any]


@pytest.fixture
async def app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[FastAPI]:
    monkeypatch.setenv("BACKEND_HOME_DIRECTORY", str(tmp_path))
    app = Application(features=[settings_feature, feature]).build()
    async with running(app):
        yield app


async def _next(home: MessageStream, event_type: str) -> _Event:
    while True:
        event = await home.next(timeout_seconds=5)
        if event["type"] == event_type:
            return event


def _room(home: _Event, room_id: str) -> _Event:
    return next(room for room in home["rooms"] if room["id"] == room_id)


async def test_a_saved_room_reaches_every_screen(app: FastAPI) -> None:
    async with (
        WebSocketTestClient(app, "/live") as here,
        WebSocketTestClient(app, "/live") as there,
        here.stream("home.watch") as home_here,
        there.stream("home.watch") as home_there,
    ):
        hallway = _room((await _next(home_here, "snapshot"))["home"], "flur")

        saved = await here.request(
            "home.change", {"rooms": {"flur": {**hallway, "name": "Diele"}}}
        )

        assert _room(saved, "flur")["name"] == "Diele"

        for home in (home_here, home_there):
            changed = await _next(home, "home")
            assert changed["home"] == saved


async def test_a_rejected_change_says_why(app: FastAPI) -> None:
    async with (
        WebSocketTestClient(app, "/live") as screen,
        screen.stream("home.watch") as watched,
    ):
        home = (await _next(watched, "snapshot"))["home"]
        hallway, office = _room(home, "flur"), _room(home, "arbeitszimmer")
        foreign = {**hallway, "lamps": office["lamps"]}

        with pytest.raises(CallFailed, match="Home rejected") as failure:
            await screen.request("home.change", {"rooms": {"flur": foreign}})

    assert failure.value.problem is not None
    assert failure.value.code == "home_rejected"
    assert (failure.value.problem.model_extra or {})["reason"].startswith(
        "Each device needs"
    )


async def test_a_preview_reaches_the_lamps_until_the_screen_leaves(
    app: FastAPI,
) -> None:
    light = {"brightness": 7, "warmth": 93}
    show = {"room_id": "arbeitszimmer", "lights": {_CEILING_LAMP: light}}
    async with (
        WebSocketTestClient(app, "/live") as watcher,
        watcher.stream("home.watch") as home,
        WebSocketTestClient(app, "/live") as screen,
    ):
        with pytest.raises(CallFailed, match="Preview not held"):
            await screen.request("preview.show", show)

        async with screen.stream("preview.hold", {"room_id": "arbeitszimmer"}) as held:
            await held.next(timeout_seconds=5)
            await screen.request("preview.show", show)

            shown = await _next(home, "lamp")
            while shown["lamp"]["light"] != light:
                shown = await _next(home, "lamp")
            assert shown["lamp"] == {"id": _CEILING_LAMP, "isOn": True, "light": light}

            await screen.socket.client_disconnect()

        given_back = await _next(home, "lamp")
        assert given_back["lamp"]["light"] != light


async def test_motion_and_switches_from_outside_are_reported(app: FastAPI) -> None:
    async with (
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
        WebSocketTestClient(app, "/live") as screen,
        screen.stream("home.watch") as home,
    ):
        moved = await http.post(f"/simulation/sensors/{_DOOR_SENSOR}/motion")
        assert moved.status_code == 204
        sensor = await _next(home, "sensor")
        while (
            not sensor["sensor"]["isActive"] or sensor["sensor"]["id"] != _DOOR_SENSOR
        ):
            sensor = await _next(home, "sensor")
        assert sensor["sensor"] == {"id": _DOOR_SENSOR, "isActive": True, "battery": 12}

        switched = await http.put(
            f"/simulation/lamps/{_CEILING_LAMP}", json={"isOn": False}
        )
        assert switched.status_code == 204
        lamp = await _next(home, "lamp")
        while lamp["lamp"]["id"] != _CEILING_LAMP or lamp["lamp"]["isOn"]:
            lamp = await _next(home, "lamp")


async def test_other_websites_cannot_connect(app: FastAPI) -> None:
    client = WebSocketTestClient(
        app, "/live", headers={"Origin": "https://other.example"}
    )

    with pytest.raises(HandshakeRejected) as rejection:
        async with client:
            pass

    assert rejection.value.status_code == 403
