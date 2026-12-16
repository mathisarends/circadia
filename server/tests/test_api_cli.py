import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from homes import write_example

from circadia.cli import main


def test_api_serves_the_home_on_the_chosen_port(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served: list[tuple[FastAPI, str, int]] = []

    def run(app: FastAPI, *, host: str, port: int) -> None:
        served.append((app, host, port))

    config = write_example(tmp_path, "circadia")
    monkeypatch.setattr("uvicorn.run", run)
    monkeypatch.setattr(
        sys, "argv", ["circadia", "--config", str(config), "api", "--offline", "--port", "9000"]
    )
    main()

    [(app, host, port)] = served
    assert (host, port) == ("127.0.0.1", 9000)
    with TestClient(app) as http:
        assert http.get("/api/health").json() == {"status": "ok"}


def test_api_refuses_to_start_with_a_broken_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("uvicorn.run", lambda *_args, **_options: pytest.fail("server started"))
    monkeypatch.setattr(
        sys, "argv", ["circadia", "--config", str(tmp_path / "circadia.yaml"), "api"]
    )
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "Run circadia init to create it." in capsys.readouterr().err
