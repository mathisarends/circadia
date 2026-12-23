from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi_canon.integrations.database import AlembicMigrations
from sqlalchemy.ext.asyncio import create_async_engine

from backend.app import create_app
from backend.features.home.infrastructure.orm import HomeRow

_MIGRATIONS = AlembicMigrations(
    metadata=HomeRow.metadata, directory=Path(__file__).parents[2] / "migrations"
)
_FRONTEND = "https://circadia.example"


@pytest.fixture
async def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    uri = f"sqlite+aiosqlite:///{tmp_path / 'backend.db'}"
    engine = create_async_engine(uri)
    await _MIGRATIONS.upgrade(engine)
    await engine.dispose()
    monkeypatch.setenv("BACKEND_DB_URI", uri)
    monkeypatch.setenv("BACKEND_FRONTEND_BASE_URL", _FRONTEND)
    return create_app()


def test_serves_the_home_from_a_migrated_database(app: FastAPI) -> None:
    with TestClient(app) as client:
        readiness = client.get("/readiness")
        home = client.get("/api/v1/home")

    assert readiness.status_code == 200
    assert home.json()["code"] == "home_not_found"


@pytest.mark.parametrize(
    ("origin", "allowed_origin"),
    [
        pytest.param(_FRONTEND, _FRONTEND, id="frontend"),
        pytest.param("https://other.example", None, id="other-site"),
    ],
)
def test_only_the_frontend_may_call_from_a_browser(
    app: FastAPI, origin: str, allowed_origin: str | None
) -> None:
    with TestClient(app) as client:
        response = client.get("/health", headers={"Origin": origin})

    assert response.headers.get("access-control-allow-origin") == allowed_origin
