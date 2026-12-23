from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi_canon import Composition
from fastapi_canon.integrations import AppIntegrations
from fastapi_canon.integrations.database import Database
from pydantic import JsonValue

from backend.features.home.feature import feature

_HOME: dict[str, JsonValue] = {
    "phases": [{"id": "abend", "name": "Abend", "start": 1110, "fade": 75, "sun": "set"}],
    "rooms": [
        {
            "id": "flur",
            "name": "Flur",
            "type": "flur",
            "x": 0,
            "z": 3.6,
            "width": 5.3,
            "depth": 1.4,
            "shape": [[0, 3.6], [5.3, 3.6], [5.3, 5], [0, 5]],
            "viewAngle": [1.12, 0.78],
            "holdSeconds": 90,
            "lamps": [{"id": "f1", "name": "Hinten", "kind": "ceiling", "x": 1.32, "z": 4.3}],
            "sensors": [
                {
                    "id": "s2",
                    "name": "Türsensor",
                    "atDoor": True,
                    "x": 5.1,
                    "y": 1.45,
                    "z": 3.72,
                    "nx": 0,
                    "nz": 1,
                    "battery": 12,
                }
            ],
            "applied": {
                "abend": {
                    "brightness": 34,
                    "warmth": 72,
                    "lamps": {"f1": {"brightness": 20, "warmth": 80}},
                }
            },
            "wantsDoor": False,
        }
    ],
    "occupiedRoomId": "flur",
    "doors": [{"id": "haustuer", "x": 5.3, "z": 4.3, "horizontal": False, "width": 0.9}],
    "spare": [{"id": "n1", "name": "Stehlampe", "kind": "floor", "x": 0, "z": 0}],
}


@pytest.fixture
def client() -> Iterator[TestClient]:
    composition = Composition(
        features=[feature], integrations=AppIntegrations(database=Database.for_test())
    )
    with TestClient(composition.build(FastAPI())) as client:
        yield client


def test_returns_the_saved_home_as_the_frontend_sent_it(client: TestClient) -> None:
    saved = client.put("/home", json=_HOME)

    assert saved.status_code == 204
    assert client.get("/home").json() == _HOME


def test_answers_not_found_before_the_first_save(client: TestClient) -> None:
    response = client.get("/home")

    assert response.status_code == 404
    assert response.json()["code"] == "home_not_found"


@pytest.mark.parametrize(
    ("change", "code"),
    [
        pytest.param({"occupiedRoomId": "keller"}, "inconsistent_home", id="unknown-room"),
        pytest.param({"curtains": []}, "request_validation_error", id="unknown-field"),
        pytest.param({"doors": [{"id": "tuer"}]}, "request_validation_error", id="incomplete-door"),
    ],
)
def test_keeps_the_saved_home_when_a_new_one_is_rejected(
    client: TestClient, change: dict[str, JsonValue], code: str
) -> None:
    client.put("/home", json=_HOME)

    rejected = client.put("/home", json=_HOME | change)

    assert rejected.status_code == 422
    assert rejected.json()["code"] == code
    assert client.get("/home").json() == _HOME
