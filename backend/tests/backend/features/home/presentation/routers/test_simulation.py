from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fastapi_canon import Application

from backend.env import feature as settings_feature
from backend.features.home.feature import feature


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("BACKEND_HOME_DIRECTORY", str(tmp_path))
    app = Application(features=[settings_feature, feature]).build()
    with TestClient(app) as client:
        yield client


def test_a_day_uses_one_clock_for_motion_and_temperature(
    client: TestClient, tmp_path: Path
) -> None:
    config = tmp_path / "circadia.yml"
    before = config.read_bytes()
    scenario = {
        "day": "2026-12-13",
        "events": [
            {"kind": "leave", "at": "08:10"},
            {"kind": "return", "at": "17:45"},
            {"kind": "visit", "at": "20:00", "room": "flur", "lux": 10},
            {"kind": "turn", "at": "20:00", "room": "arbeitszimmer", "temperature": 23},
        ],
    }
    response = client.post("/simulation/day", json=scenario)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    steps = {(s["at"][11:19], s["room"]): s for s in response.json()}
    assert steps["08:30:00", "arbeitszimmer"]["temperature"] == 17
    assert steps["08:30:00", "arbeitszimmer"]["heatingReason"] == "away"
    assert steps["17:45:00", "arbeitszimmer"]["temperature"] == 21
    assert steps["20:00:00", "arbeitszimmer"]["temperature"] == 23
    assert steps["20:00:00", "arbeitszimmer"]["heatingReason"] == "manual"
    assert steps["20:00:00", "flur"]["temperature"] is None
    assert steps["20:00:00", "flur"]["scene"] is not None
    assert steps["20:01:30", "flur"]["scene"] is None
    assert config.read_bytes() == before


def test_the_next_day_starts_without_previous_overrides(client: TestClient) -> None:
    client.post("/simulation/day", json={"events": [{"kind": "leave", "at": "07:00"}]})
    response = client.post("/simulation/day", json={})
    assert response.status_code == 200
    assert {step["away"] for step in response.json()} == {False}


@pytest.mark.parametrize(
    "event",
    [
        pytest.param(
            {"kind": "turn", "at": "20:00", "room": "flur", "temperature": 23},
            id="unheated-room",
        ),
        pytest.param(
            {"kind": "visit", "at": "12:30", "room": "unbekannt"}, id="unknown-room"
        ),
        pytest.param({"kind": "leave", "at": "02:15"}, id="spring-gap"),
    ],
)
def test_rejects_an_impossible_day(
    client: TestClient, event: dict[str, object]
) -> None:
    response = client.post(
        "/simulation/day", json={"day": "2026-03-29", "events": [event]}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "home_rejected"


@pytest.mark.parametrize(
    "event",
    [
        pytest.param(
            {"kind": "turn", "at": "15:00", "room": "arbeitszimmer", "temperature": 99},
            id="invalid-setpoint",
        ),
        pytest.param(
            {"kind": "leave", "at": "10:00", "room": "flur"}, id="leave-with-room"
        ),
    ],
)
def test_rejects_invalid_events(client: TestClient, event: dict[str, object]) -> None:
    response = client.post("/simulation/day", json={"events": [event]})
    assert response.status_code == 422
