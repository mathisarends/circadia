import json
from collections.abc import Iterator
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Self
from uuid import UUID

import aiomqtt
import pytest
from fastapi.testclient import TestClient
from fastapi_canon import Application, inspect_app

from backend.env import EnvSettings, feature as settings_feature
from backend.features.timeline.feature import feature
from circadia.adapters import diagnostics
from circadia.history import inspect_timeline

_ROOT = Path(__file__).resolve().parents[7]
_READ = "read-timeline-without-sending-commands"
_CONTROL = "send-commands-without-reading-history"
_PEOPLE = "people-traces-have-their-own-permission"
_OBSERVE = "report-recognition-without-access-to-history"
_PRIVATE = {"Authorization": f"Bearer {_PEOPLE}"}
_OBSERVER = {"Authorization": f"Bearer {_OBSERVE}"}
_READER = {"Authorization": f"Bearer {_READ}"}
_CONTROLLER = {"Authorization": f"Bearer {_CONTROL}"}


@pytest.fixture
def client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> Iterator[TestClient]:
    database = tmp_path / "home.db"
    trace = _ROOT / "examples" / getattr(request, "param", "kitchen.jsonl")
    list(inspect_timeline(database, after=0, simulate=trace, rebuild=False))
    monkeypatch.setenv("BACKEND_TIMELINE", str(database))
    monkeypatch.setenv("BACKEND_TIMELINE_READ_TOKEN", _READ)
    monkeypatch.setenv("BACKEND_TIMELINE_CONTROL_TOKEN", _CONTROL)
    monkeypatch.setenv("BACKEND_TIMELINE_PEOPLE_TOKEN", _PEOPLE)
    monkeypatch.setenv("BACKEND_TIMELINE_OBSERVE_TOKEN", _OBSERVE)
    config = tmp_path / "home.yml"
    content = (_ROOT / "config" / "circadia.yml").read_text(encoding="utf-8")
    config.write_text(
        content + "\npresence: {accept_speakers: true, people: {alex: {}}}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("BACKEND_ENGINE_CONFIG", str(config))
    monkeypatch.setenv("MQTT_USERNAME", "api")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    app = Application(features=[settings_feature, feature]).build()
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


def test_every_operation_declares_bearer_authentication_and_permission() -> None:
    app = Application(features=[settings_feature, feature]).build()
    operations = inspect_app(app).operations
    assert {op.operation_id for op in operations} == {
        "timeline.state",
        "timeline.events",
        "timeline.periods",
        "timeline.request",
        "timeline.people",
        "timeline.reports",
        "timeline.stays",
        "timeline.recognize",
    }
    for endpoint in operations:
        assert endpoint.gates == ("identify", "allows")
    for methods in app.openapi()["paths"].values():
        for operation in methods.values():
            assert operation["security"] == [{"HTTPBearer": []}]
            assert {"401", "403"} <= operation["responses"].keys()


@pytest.mark.parametrize(
    "value",
    [None, "", "Basic unknown", "Bearer", "Bearer invalid", f"Bearer {_READ} extra"],
)
def test_missing_or_invalid_token_requests_authentication(
    client: TestClient, value: str | None
) -> None:
    headers = {"Authorization": value} if value is not None else {}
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


@pytest.mark.parametrize(
    ("method", "path", "allowed"),
    [
        ("GET", "state", _READER),
        ("GET", "events", _READER),
        ("GET", "periods", _READER),
        ("GET", "people", _PRIVATE),
        ("GET", "people/events", _PRIVATE),
        ("GET", "people/stays", _PRIVATE),
        ("POST", "rooms/hallway/intent", _CONTROLLER),
        ("POST", "observations/speaker", _OBSERVER),
    ],
)
def test_each_route_rejects_all_other_permissions(
    client: TestClient, method: str, path: str, allowed: dict[str, str]
) -> None:
    denied = [
        client.request(method, f"/timeline/{path}", headers=headers)
        for headers in (_READER, _PRIVATE, _CONTROLLER, _OBSERVER)
        if headers != allowed
    ]
    assert [response.status_code for response in denied] == [403, 403, 403]
    assert {response.json()["code"] for response in denied} == {"timeline_forbidden"}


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
    app = Application(features=[settings_feature, feature]).build()
    with TestClient(app) as session:
        response = session.get("/timeline/state", headers=_READER)
    assert response.status_code == 503
    assert response.json()["code"] == "timeline_unavailable"
    assert not missing.exists()


@pytest.mark.parametrize("client", ["household.jsonl"], indirect=True)
def test_people_data_stays_out_of_public_views(client: TestClient) -> None:
    for resource in ("state", "events", "periods", "events?kind=speaker.recognized"):
        response = client.get(f"/timeline/{resource}", headers=_READER)
        assert response.status_code == 200
        assert "alex" not in response.text and "sam" not in response.text
    for resource in ("people", "people/events", "people/stays"):
        for headers in (_READER, _OBSERVER, _CONTROLLER):
            assert (
                client.get(f"/timeline/{resource}", headers=headers).status_code == 403
            )
    response = client.get("/timeline/events?audience=people", headers=_READER)
    assert response.status_code == 422
    assert client.get("/timeline/state", headers=_PRIVATE).status_code == 403


@pytest.mark.parametrize("client", ["household.jsonl"], indirect=True)
def test_private_timeline_includes_home_and_room_stays(client: TestClient) -> None:
    current = client.get("/timeline/people", headers=_PRIVATE).json()
    assert [p["person"] for p in current["people"]] == ["alex", "sam"]
    assert current["cursor"] == 12
    params = {"person": "alex", "metric": "person.visit", "room": "living"}
    stays = client.get("/timeline/people/stays", headers=_PRIVATE, params=params)
    assert stays.status_code == 200 and stays.headers["Cache-Control"] == "no-store"
    (living,) = stays.json()
    assert living["duration_seconds"] == 65 and living["evidence"] == "voice"
    reports = client.get(
        "/timeline/people/events?person=alex&after=7&kind=speaker.recognized",
        headers=_PRIVATE,
    ).json()
    assert reports["cursor"] == 12
    assert [e["sequence"] for e in reports["events"]] == [9]


def test_observers_can_only_report_configured_recent_evidence(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    broker = _Publisher()
    monkeypatch.setattr(aiomqtt, "Client", broker)
    monkeypatch.setattr(diagnostics, "datetime", _Clock)
    report = {
        "id": str(UUID(int=9)),
        "person": "alex",
        "room": "hallway",
        "occurred_at": "2026-12-26T17:00:00Z",
        "confidence": 0.97,
    }
    path = "/timeline/observations/speaker"
    for headers in (_READER, _PRIVATE, _CONTROLLER):
        assert client.post(path, headers=headers, json=report).status_code == 403
    assert (
        client.post(
            "/timeline/rooms/hallway/intent", headers=_OBSERVER, json={"action": "off"}
        ).status_code
        == 403
    )
    invalid = client.post(path, headers=_OBSERVER, json={**report, "person": "other"})
    assert (
        invalid.status_code == 422 and invalid.json()["code"] == "observation_rejected"
    )
    assert (
        client.post(path, headers=_OBSERVER, json={**report, "audio": "x"}).status_code
        == 422
    )
    result = client.post(path, headers=_OBSERVER, json=report)
    assert result.status_code == 202 and result.json()["correlationId"] == report["id"]
    (published,) = broker.sent
    topic, message, retain = published
    assert topic == "circadia/observations/speaker" and not retain
    assert json.loads(message) == report


class _Clock(datetime):
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls(2026, 12, 26, 17, 0, 10, tzinfo=UTC).astimezone(tz)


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
