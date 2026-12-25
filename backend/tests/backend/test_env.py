import pytest
from pydantic import ValidationError

from backend.env import EnvSettings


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
