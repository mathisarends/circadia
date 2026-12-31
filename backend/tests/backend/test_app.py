import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from fastapi_canon import inspect_app
from fastapi_canon.testing import WebSocketTestClient, running
from fastapi_canon.websockets.testing import MessageStream

from backend.app import create_app
from backend.features.home.application import LiveHome
from backend.features.home.domain import RoomClimate
from backend.features.home.infrastructure import background

_FRONTEND = "https://circadia.example"


@pytest.fixture(autouse=True)
def _environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_HOME_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("BACKEND_FRONTEND_BASE_URL", _FRONTEND)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as client:
        yield client


def test_serves_the_home_of_the_configured_directory(
    client: TestClient, tmp_path: Path
) -> None:
    home = client.get("/api/v1/home").json()

    assert [room["id"] for room in home["rooms"]] == [
        "arbeitszimmer",
        "flur",
        "schlafzimmer",
    ]
    assert {path.name for path in tmp_path.iterdir()} >= {
        "circadia.yml",
        "floorplan.yml",
    }


@pytest.mark.parametrize(
    ("origin", "allowed_origin"),
    [
        pytest.param(_FRONTEND, _FRONTEND, id="frontend"),
        pytest.param("https://other.example", None, id="other-site"),
    ],
)
def test_only_the_frontend_may_call_from_a_browser(
    client: TestClient, origin: str, allowed_origin: str | None
) -> None:
    response = client.get("/health", headers={"Origin": origin})

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == allowed_origin


def test_only_these_operations_need_neither_a_token_nor_a_trusted_origin() -> None:
    open_operations = {
        operation.operation_id
        for feature in inspect_app(create_app()).features
        for operation in (*feature.operations, *feature.websocket_operations)
        if not operation.gates
    }

    assert open_operations == {
        "health.get",
        "home.get",
        "simulation.leave_room",
        "simulation.report_motion",
        "simulation.simulate_day",
        "simulation.switch_lamp",
    }


async def _changed_home(watched: MessageStream) -> dict[str, Any]:
    while True:
        event = await watched.next(timeout_seconds=5)
        if event["type"] == "home":
            return event["home"]


def _keep_the_hall_lit_for_two_minutes(home_directory: Path) -> None:
    config = home_directory / "circadia.yml"
    before = config.read_text(encoding="utf-8")
    after = before.replace("turn_off_after: 90s", "turn_off_after: 2m")
    config.write_text(after, encoding="utf-8")


async def test_an_edit_to_the_files_reaches_an_open_screen(tmp_path: Path) -> None:
    app = create_app()
    async with (
        running(app),
        WebSocketTestClient(app, "/api/v1/live") as screen,
        screen.stream("home.watch") as watched,
    ):
        await watched.next(timeout_seconds=5)
        _keep_the_hall_lit_for_two_minutes(tmp_path)

        home = await _changed_home(watched)

    hold_seconds = {room["id"]: room["holdSeconds"] for room in home["rooms"]}
    assert hold_seconds["flur"] == 120


def test_health_checks_leave_no_log_line(capsys: pytest.CaptureFixture[str]) -> None:
    with TestClient(create_app()) as client:
        client.get("/health")
        client.get("/api/v1/home")

    logs = capsys.readouterr().err
    assert "home.get" in logs
    assert "health.get" not in logs


def test_an_unavailable_service_is_logged_even_if_only_errors_are(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    token = "read-timeline-without-sending-commands"
    monkeypatch.setenv("BACKEND_LOG_LEVEL", "ERROR")
    monkeypatch.setenv("BACKEND_TIMELINE_READ_TOKEN", token)
    with TestClient(create_app()) as client:
        client.get("/api/v1/home")
        response = client.get(
            "/api/v1/timeline/state", headers={"Authorization": f"Bearer {token}"}
        )

    assert response.status_code == 503
    logs = capsys.readouterr().err
    assert "timeline.state" in logs
    assert "home.get" not in logs


async def test_quick_checks_of_the_files_leave_no_log_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    app = create_app()
    async with (
        running(app),
        WebSocketTestClient(app, "/api/v1/live") as screen,
        screen.stream("home.watch") as watched,
    ):
        await watched.next(timeout_seconds=5)
        _keep_the_hall_lit_for_two_minutes(tmp_path)

        await _changed_home(watched)

    logs = capsys.readouterr().err
    assert "home.watch" in logs
    assert "job.completed" not in logs


async def test_a_slow_check_of_the_files_is_logged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def reload(_live: LiveHome) -> None:
        await asyncio.sleep(1.1)

    monkeypatch.setattr(LiveHome, "reload", reload)
    logs = ""
    async with running(create_app()), asyncio.timeout(5):
        while "job.completed" not in logs:
            await asyncio.sleep(0.05)
            logs += capsys.readouterr().err

    assert "keep_up" in logs


async def test_live_climate_reaches_an_open_screen(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    is_watching = asyncio.Event()

    async def read_climate(_rooms: tuple[str, ...]) -> dict[str, RoomClimate]:
        await is_watching.wait()
        return {"flur": RoomClimate(21.5, 65, "ventilate")}

    monkeypatch.setenv("BACKEND_LIVE_CLIMATE", "true")
    monkeypatch.setattr(background, "read_climate", read_climate)
    app = create_app()
    async with (
        running(app),
        WebSocketTestClient(app, "/api/v1/live") as screen,
        screen.stream("home.watch") as watched,
    ):
        await watched.next(timeout_seconds=5)
        is_watching.set()

        home = await _changed_home(watched)

    assert home["climate"] == {
        "flur": {"temperature": 21.5, "humidity": 65, "advice": "ventilate"}
    }
    assert "job.completed" in capsys.readouterr().err
