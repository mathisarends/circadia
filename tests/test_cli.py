import json
import sys
from pathlib import Path

import pytest

from circadia.cli import main
from circadia.config import MqttSettings, load


def test_check_lists_the_rooms(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["circadia", "check"])
    main()
    assert capsys.readouterr().out == "Valid configuration for hallway, study, kitchen\n"


def test_explain_shows_zone_winners_and_manual_release_by_lamp_name(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = load(Path("config/zones.yaml"))
    floor = str(config.lights["stehlampe"])
    ceiling = str(config.lights["decke"])

    async def read(_room: str, _settings: MqttSettings) -> dict[str, object]:
        return {
            "reason": "manual_lights",
            "scene": "evening",
            "lamp_rules": {
                floor: {"rule": "manual", "scene": None},
                ceiling: {"rule": "tisch.essen", "scene": "tischlicht"},
            },
            "manual_lights": {
                floor: {
                    "release": "vacancy or clear_override",
                    "properties": ["brightness"],
                    "until": None,
                }
            },
        }

    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    monkeypatch.setattr("circadia.runtime.read_room", read)
    args = ["circadia", "--config", "config/zones.yaml", "explain", "wohnzimmer"]
    monkeypatch.setattr(sys, "argv", args)
    main()
    text = capsys.readouterr().out
    assert "stehlampe (brightness) until vacancy or clear_override" in text
    assert "decke" in text and "tisch.essen -> tischlicht" in text
    monkeypatch.setattr(sys, "argv", [*args, "--json"])
    main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["lamp_rules"]["decke"]["rule"] == "tisch.essen"
    assert payload["manual_lights"]["stehlampe"]["properties"] == ["brightness"]


def test_replay_prints_a_summary(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["circadia", "replay", "examples/hallway.jsonl"])
    main()
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["elapsed"] == 42


@pytest.mark.parametrize(
    ("args", "key", "expected"),
    [
        (["check", "--json"], "rooms", ["wohnzimmer", "flur"]),
        (["plan", "wohnzimmer", "--date", "2026-12-12", "--json"], "modes", {"movie": "kino"}),
        (["simulate", "flur", "--at", "23:30", "--motion", "--json"], "target", "orientierung"),
        (
            ["simulate", "flur", "--at", "12:00", "--motion", "--lux", "200", "--json"],
            "commands",
            [],
        ),
        (
            ["simulate", "wohnzimmer", "--at", "12:00", "--presence", "--mode", "movie", "--json"],
            "target",
            "kino",
        ),
        (["schema"], "title", "Config"),
    ],
)
def test_offline_tools(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    key: str,
    expected: object,
) -> None:
    monkeypatch.setattr(sys, "argv", ["circadia", "--config", "config/ambient.yaml", *args])
    main()
    assert json.loads(capsys.readouterr().out)[key] == expected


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
