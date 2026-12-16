import sys
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.dashboard import main


def test_server_uses_selected_plan_and_local_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("Local dashboard")
    args = ["circadia-server", "--config", "config/circadia.yaml", "--assets", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", args)
    started = []

    def run(app: FastAPI, *, host: str, port: int) -> None:
        started.append((host, port))
        with TestClient(app) as client:
            assert client.get("/").text == "Local dashboard"
            response = client.get("/api/simulation?minute=0&lux=0&occupied=0")
            assert response.json()["rooms"][0]["room"] == "hallway"

    monkeypatch.setattr(uvicorn, "run", run)
    main()
    assert started == [("127.0.0.1", 8765)]


def test_missing_assets_explain_how_to_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["circadia-server", "--assets", str(tmp_path)])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "npm --prefix frontend run build" in capsys.readouterr().err
