from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from circadia.config import load
from circadia_server.dashboard import dashboard


def _client(tmp_path: Path, plan: str = "preview/circadia.yaml") -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<title>Circadia</title>")
    config = load(Path("config") / plan)
    server = TestServer(dashboard(config, tmp_path))
    return TestClient(server)


async def test_dashboard_compares_motion_and_presence_in_plan_order(tmp_path: Path) -> None:
    async with _client(tmp_path) as client:
        page = await client.get("/")
        assert await page.text() == "<title>Circadia</title>"
        response = await client.get("/api/simulation?day=2026-12-13&minute=1290&lux=15&occupied=1")
        data = await response.json()
        assert data["timezone"] == "Europe/Berlin"
        assert data["phase"] == "evening"
        assert [room["scene"] for room in data["rooms"]] == [
            "abendrot",
            "warm",
            "gedimmt",
            "kochen",
        ]
        assert [room["label"] for room in data["rooms"]] == [
            "Wohnzimmer",
            "Flur",
            "Schlafzimmer",
            "Küche",
        ]
        assert data["rooms"][0]["lamps"][0]["brightness"] == 45
        assert data["rooms"][1]["schedule"]["22:00:00"] == "nachtlicht"
        later = await client.get("/api/simulation?day=2026-12-13&minute=1320&lux=50&occupied=1")
        rooms = (await later.json())["rooms"]
        assert rooms[1]["scene"] == "nachtlicht"
        assert rooms[2]["reason"] == "daylight" and rooms[2]["scene"] is None
        assert rooms[2]["target"] == "gedimmt" and rooms[2]["lamps"] == []


async def test_date_changes_solar_phase_and_scene_together(tmp_path: Path) -> None:
    async with _client(tmp_path) as client:
        for day, phase, scene in [
            ("2026-06-13", "day", "tageslicht"),
            ("2026-12-13", "evening", "abendrot"),
        ]:
            response = await client.get(f"/api/simulation?day={day}&minute=1020&lux=15&occupied=1")
            data = await response.json()
            assert data["phase"] == phase
            assert data["rooms"][0]["scene"] == scene


async def test_no_visit_keeps_the_schedule_but_never_turns_on_lights(tmp_path: Path) -> None:
    async with _client(tmp_path, "circadia.yaml") as client:
        response = await client.get("/api/simulation?minute=0&lux=0&occupied=false")
        rooms = (await response.json())["rooms"]
        assert rooms[0]["target"] == "dim"
        assert [room["reason"] for room in rooms] == ["vacant"] * 3
        assert [room["scene"] for room in rooms] == [None] * 3


async def test_preview_describes_lamp_recipes_without_hardware_ids(tmp_path: Path) -> None:
    async with _client(tmp_path, "ambient.yaml") as client:
        response = await client.get("/api/simulation?day=2026-12-13&minute=1290&lux=12&occupied=1")
        assert "00000000" not in await response.text()
        lamps = (await response.json())["rooms"][0]["lamps"]
        assert lamps[0]["kelvin"] == 2399
        assert lamps[1]["color"] == "#FF914D"
        assert lamps[2]["brightness"] == 0


@pytest.mark.parametrize("query", ["minute=1440", "lux=-1", "lux=nan", "occupied=maybe", "day=bad"])
async def test_invalid_scenario_does_not_run(tmp_path: Path, query: str) -> None:
    async with _client(tmp_path) as client:
        params = {"minute": "0", "lux": "1", "occupied": "1"}
        key, value = query.split("=")
        params[key] = value
        response = await client.get("/api/simulation", params=params)
        assert response.status == 400
