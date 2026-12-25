from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app

_FRONTEND = "https://circadia.example"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("BACKEND_HOME_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("BACKEND_FRONTEND_BASE_URL", _FRONTEND)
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
