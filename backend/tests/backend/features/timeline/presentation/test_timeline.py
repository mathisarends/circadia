import json
from collections.abc import Iterator
from pathlib import Path
from typing import Self
from uuid import UUID

import aiomqtt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi_canon import Composition, inspect_app

from backend.env import EnvSettings
from backend.features.timeline.feature import feature
from circadia.history import inspect_timeline

_ROOT = Path(__file__).resolve().parents[6]
_READ = "read-timeline-without-sending-commands"
_CONTROL = "send-commands-without-reading-history"
_READER = {"Authorization": f"Bearer {_READ}"}
_CONTROLLER = {"Authorization": f"Bearer {_CONTROL}"}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    database = tmp_path / "home.db"
    trace = _ROOT / "examples" / "kitchen.jsonl"
    list(inspect_timeline(database, after=0, simulate=trace, rebuild=False))
    monkeypatch.setenv("BACKEND_TIMELINE", str(database))
    monkeypatch.setenv("BACKEND_TIMELINE_READ_TOKEN", _READ)
    monkeypatch.setenv("BACKEND_TIMELINE_CONTROL_TOKEN", _CONTROL)
    monkeypatch.setenv("BACKEND_ENGINE_CONFIG", str(_ROOT / "config" / "circadia.yml"))
    monkeypatch.setenv("MQTT_USERNAME", "api")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    app = Composition(features=[feature]).build(FastAPI())
    with TestClient(app) as session:
        yield session


def test_repeated_credentials_fail_without_revealing_the_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BACKEND_TIMELINE_READ_TOKEN", _READ)
    monkeypatch.setenv("BACKEND_TIMELINE_CONTROL_TOKEN", _READ)
    with pytest.raises(ValueError, match="different token") as error:
        EnvSettings()
    assert _READ not in str(error.value)


def test_every_operation_requires_its_own_permission() -> None:
    app = Composition(features=[feature]).build(FastAPI())
    (timeline,) = inspect_app(app).features
    gates = {op.operation_id: op.gates for op in timeline.operations}
    assert gates == {
        "timeline.state": ("identify", "read_home"),
        "timeline.events": ("identify", "read_home"),
        "timeline.periods": ("identify", "read_home"),
        "timeline.request": ("identify", "control_rooms"),
    }
    for methods in app.openapi()["paths"].values():
        for operation in methods.values():
            assert operation["security"] == [{"HTTPBearer": []}]
            assert {"401", "403"} <= operation["responses"].keys()


@pytest.mark.parametrize("value", ["", "Basic unknown", "Bearer invalid"])
def test_missing_or_invalid_token_requests_authentication(
    client: TestClient, value: str
) -> None:
    headers = {"Authorization": value} if value else {}
    response = client.get("/timeline/state", headers=headers)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["code"] == "timeline_unauthenticated"


def test_reading_requires_a_reader_token(client: TestClient) -> None:
    response = client.get("/timeline/events", headers=_CONTROLLER)
    assert response.status_code == 403
    assert response.json()["code"] == "timeline_forbidden"
    assert "WWW-Authenticate" not in response.headers
    assert response.headers["Cache-Control"] == "no-store"
    assert _CONTROL not in response.text


def test_cannot_send_commands_with_read_access(client: TestClient) -> None:
    response = client.post(
        "/timeline/rooms/hallway/intent", json={"action": "off"}, headers=_READER
    )
    assert response.status_code == 403


def test_snapshot_and_event_cursor_agree(client: TestClient) -> None:
    state = client.get("/timeline/state", headers=_READER)
    assert state.status_code == 200 and state.headers["Cache-Control"] == "no-store"
    (room,) = state.json()["rooms"]
    assert room["room"] == "kitchen" and room["occupied"] is False
    assert room["lamps"][0]["brightness"] == 42
    cursor = state.json()["cursor"]
    new = client.get("/timeline/events", params={"after": cursor}, headers=_READER)
    assert new.json()["events"] == [] and new.json()["cursor"] == cursor


def test_filter_and_resume_without_repeating_an_event(client: TestClient) -> None:
    params = {
        "kind": "light.changed",
        "room": "kitchen",
        "device": "ceiling",
        "since": "2026-12-26T17:02:02Z",
        "until": "2026-12-26T17:16:00Z",
        "limit": 1,
    }
    first = client.get("/timeline/events", params=params, headers=_READER).json()
    assert first["has_more"] and first["events"][0]["sequence"] == 3
    params["after"] = first["cursor"]
    second = client.get("/timeline/events", params=params, headers=_READER).json()
    assert not second["has_more"] and second["cursor"] == 6
    assert second["events"][0]["event"]["payload"]["origin"] == "manual"


def test_overlapping_room_period(client: TestClient) -> None:
    result = client.get(
        "/timeline/periods",
        params={"metric": "room.visit", "since": "2026-12-26T17:08:00Z"},
        headers=_READER,
    )
    assert result.status_code == 200
    (visit,) = result.json()
    assert visit["duration_seconds"] == 720


@pytest.mark.parametrize(
    "query",
    [
        "limit=501",
        "after=-1",
        "since=2026-01-02",
        "until=2026-01-01T10:00Z&since=2026-01-02T10:00Z",
    ],
)
def test_invalid_windows_fail(client: TestClient, query: str) -> None:
    result = client.get(f"/timeline/events?{query}", headers=_READER)
    assert result.status_code == 422


def test_unknown_scene_never_reaches_a_broker(client: TestClient) -> None:
    result = client.post(
        "/timeline/rooms/hallway/intent",
        json={"action": "scene", "scene": "not-configured"},
        headers=_CONTROLLER,
    )
    assert result.status_code == 422 and result.json()["code"] == "intent_rejected"


def test_request_publishes_once_without_retain(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    broker = _Publisher()
    monkeypatch.setattr(aiomqtt, "Client", broker)
    response = client.post(
        "/timeline/rooms/hallway/intent", json={"action": "off"}, headers=_CONTROLLER
    )
    assert response.status_code == 202
    assert response.headers["Cache-Control"] == "no-store"
    identifier = response.json()["correlationId"]
    assert UUID(identifier).version == 4
    topic, message, retain = broker.sent[0]
    assert len(broker.sent) == 1
    assert topic == "circadia/rooms/hallway/intent" and not retain
    assert json.loads(message) == {"action": "off", "correlation_id": identifier}


def test_missing_database_does_not_create_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "missing.db"
    monkeypatch.setenv("BACKEND_TIMELINE", str(missing))
    monkeypatch.setenv("BACKEND_TIMELINE_READ_TOKEN", _READ)
    app = Composition(features=[feature]).build(FastAPI())
    with TestClient(app) as session:
        response = session.get("/timeline/state", headers=_READER)
    assert response.status_code == 503
    assert not missing.exists()


class _Publisher:
    def __init__(self) -> None:
        self.sent: list[tuple[str, bytes, bool]] = []

    def __call__(self, *_args: object, **_kwargs: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        pass

    async def publish(
        self, topic: str, payload: bytes, *, qos: int, retain: bool
    ) -> None:
        self.sent.append((topic, payload, retain))
