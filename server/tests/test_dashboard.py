from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server.app import create_dashboard


def _client(tmp_path: Path, plan: str = "preview/circadia.yaml") -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("export {}")
    (tmp_path / "index.html").write_text("<title>Circadia</title>")
    return TestClient(create_dashboard(Path("config") / plan, tmp_path))


def test_dashboard_compares_motion_and_presence_in_plan_order(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        page = client.get("/")
        assert page.text == "<title>Circadia</title>"
        assert page.headers["cache-control"] == "no-cache"
        assert client.get("/assets/app.js").text == "export {}"
        response = client.get("/api/simulation?day=2026-12-13&minute=1290&lux=15&occupied=1")
        assert response.headers["cache-control"] == "no-store"
        data = response.json()
        assert data["day"] == "2026-12-13"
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
        later = client.get("/api/simulation?day=2026-12-13&minute=1320&lux=50&occupied=1")
        rooms = later.json()["rooms"]
        assert rooms[1]["scene"] == "nachtlicht"
        assert rooms[2]["reason"] == "daylight" and rooms[2]["scene"] is None
        assert rooms[2]["target"] == "gedimmt" and rooms[2]["lamps"] == []


def test_date_changes_solar_phase_and_scene_together(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        for day, phase, scene in [
            ("2026-06-13", "day", "tageslicht"),
            ("2026-12-13", "evening", "abendrot"),
        ]:
            response = client.get(f"/api/simulation?day={day}&minute=1020&lux=15&occupied=1")
            data = response.json()
            assert data["phase"] == phase
            assert data["rooms"][0]["scene"] == scene


def test_head_returns_cache_policy_without_body(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        page = client.head("/")
        assert page.status_code == 200
        assert page.headers["cache-control"] == "no-cache"
        preview = client.head("/api/simulation?minute=0&lux=0&occupied=1")
        assert preview.status_code == 200
        assert preview.headers["cache-control"] == "no-store"
        assert preview.content == b""


def test_no_visit_keeps_the_schedule_but_never_turns_on_lights(tmp_path: Path) -> None:
    with _client(tmp_path, "circadia.yaml") as client:
        response = client.get("/api/simulation?minute=0&lux=0&occupied=false")
        rooms = response.json()["rooms"]
        assert rooms[0]["target"] == "dim"
        assert [room["reason"] for room in rooms] == ["vacant"] * 3
        assert [room["scene"] for room in rooms] == [None] * 3


def test_preview_describes_lamp_recipes_without_hardware_ids(tmp_path: Path) -> None:
    with _client(tmp_path, "ambient.yaml") as client:
        response = client.get("/api/simulation?day=2026-12-13&minute=1290&lux=12&occupied=1")
        assert "00000000" not in response.text
        lamps = response.json()["rooms"][0]["lamps"]
        assert lamps[0]["kelvin"] == 2399
        assert lamps[1]["color"] == "#FF914D"
        assert lamps[2]["brightness"] == 0


@pytest.mark.parametrize(
    "query",
    ["minute=1440", "lux=-1", "lux=nan", "occupied=maybe", "day=bad", "day=2101-01-01", "extra=1"],
)
def test_invalid_scenario_does_not_run(tmp_path: Path, query: str) -> None:
    with _client(tmp_path) as client:
        params = {"minute": "0", "lux": "1", "occupied": "1"}
        key, value = query.split("=")
        params[key] = value
        response = client.get("/api/simulation", params=params)
        assert response.status_code == 400
        assert response.text == "Invalid simulation parameters"
