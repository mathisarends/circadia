import json
import sys
from pathlib import Path

import pytest

from circadia.cli import main


def test_check_lists_the_rooms(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["circadia", "check"])
    main()
    assert capsys.readouterr().out == "Valid configuration for hallway, study, kitchen\n"


def test_replay_prints_a_summary(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["circadia", "replay", "examples/hallway.jsonl"])
    main()
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["elapsed"] == 42


@pytest.mark.parametrize(
    ("content", "message"),
    [("timezone: [", "parsing"), ("timezone: UTC\ntimezone: UTC\n", "Duplicate YAML key")],
)
def test_broken_configuration_exits_with_a_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    content: str,
    message: str,
) -> None:
    path = tmp_path / "broken.yaml"
    path.write_text(content)
    monkeypatch.setattr(sys, "argv", ["circadia", "--config", str(path), "check"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert message in capsys.readouterr().err
