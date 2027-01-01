from pathlib import Path

import pytest
from fastapi_canon.cli import main
from pydantic import ValidationError

from backend.env import EnvSettings

_ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


def test_reads_the_frontend_origin_without_its_trailing_slash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BACKEND_FRONTEND_BASE_URL", "https://circadia.example/")

    assert EnvSettings().frontend_base_url == "https://circadia.example"


def test_rejects_a_frontend_url_without_a_scheme(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BACKEND_FRONTEND_BASE_URL", "circadia.example")

    with pytest.raises(ValidationError, match="Frontend URL"):
        EnvSettings()


def test_cli_names_an_invalid_timeline_token_without_printing_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    token = "too-short-to-read"
    monkeypatch.setenv("BACKEND_TIMELINE_READ_TOKEN", token)

    result = main(["inspect", "--app", "backend.app:create_app"])

    output = capsys.readouterr()
    assert result == 2
    assert "EnvSettings.timeline_read_token" in output.err
    assert token not in output.out + output.err


def test_the_env_example_lists_every_setting(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = main(["settings", "export", "backend.app:create_application"])

    assert result == 0
    assert capsys.readouterr().out == _ENV_EXAMPLE.read_text(encoding="utf-8")
