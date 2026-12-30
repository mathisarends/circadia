import json
import sys
import tomllib
from pathlib import Path

import pytest
import structlog
from homes import write_example

from circadia import runtime
from circadia.cli import main
from circadia.config import MqttSettings, load, read_document


def test_timeline_simulation_survives_rebuild_without_live_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    command = ["circadia", "timeline", str(tmp_path / "home.db")]
    monkeypatch.setattr(sys, "argv", [*command, "--simulate", "examples/kitchen.jsonl"])
    main()
    original = capsys.readouterr().out.splitlines()
    monkeypatch.setattr(sys, "argv", [*command, "--rebuild", "--after", "1"])
    main()
    assert len(original) == 6
    assert capsys.readouterr().out.splitlines() == original[1:]


def test_check_lists_the_rooms(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["circadia", "check"])
    main()
    assert (
        capsys.readouterr().out == "Valid configuration for hallway, study, kitchen\n"
    )


def test_version_names_the_release(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    text = Path("engine/pyproject.toml").read_text(encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["circadia", "--version"])
    with pytest.raises(SystemExit) as stopped:
        main()
    assert stopped.value.code == 0
    assert (
        capsys.readouterr().out
        == f"circadia {tomllib.loads(text)['project']['version']}\n"
    )


@pytest.fixture
def explain_command(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    config = load(Path("config/zones.yml"))
    floor = str(config.rooms["wohnzimmer"].settings.lamps["stehlampe"].hue)
    ceiling = str(config.rooms["wohnzimmer"].settings.lamps["decke"].hue)

    async def read(_room: str, _settings: MqttSettings) -> dict[str, object]:
        return {
            "reason": "manual_lights",
            "scene": "abend",
            "lamp_rules": {
                floor: {"rule": "manual", "scene": None},
                ceiling: {"rule": "esstisch.tischlicht", "scene": "tischlicht"},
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
    monkeypatch.setattr(runtime, "read_room", read)
    return ["circadia", "--config", "config/zones.yml", "explain", "wohnzimmer"]


def test_the_log_goes_to_stderr_and_leaves_json_reports_intact(
    explain_command: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def read(_room: str, _settings: MqttSettings) -> dict[str, object]:
        structlog.get_logger("probe").warning("probe.logged", attempt=2)
        return {"reason": "vacant"}

    monkeypatch.setattr(runtime, "read_room", read)
    monkeypatch.setattr(sys, "argv", [*explain_command, "--json"])
    main()
    printed = capsys.readouterr()
    assert json.loads(printed.out)["room"] == "wohnzimmer"
    assert "[warning  ] probe.logged attempt=2" in printed.err


def test_explain_shows_zone_winners_and_manual_release_by_lamp_name(
    explain_command: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", explain_command)
    main()
    text = capsys.readouterr().out
    assert "stehlampe (brightness) until vacancy or clear_override" in text
    assert "decke" in text and "esstisch.tischlicht -> tischlicht" in text


def test_explain_json_names_the_lamps(
    explain_command: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", [*explain_command, "--json"])
    main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["lamp_rules"]["decke"]["rule"] == "esstisch.tischlicht"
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
        (
            ["show", "wohnzimmer", "--date", "2026-12-12", "--json"],
            "modes",
            {"movie": "kino"},
        ),
        (
            ["simulate", "flur", "--at", "23:30", "--motion", "--json"],
            "target",
            "orientierung",
        ),
        (
            ["simulate", "flur", "--at", "12:00", "--motion", "--lux", "200", "--json"],
            "commands",
            [],
        ),
        (
            [
                "simulate",
                "wohnzimmer",
                "--at",
                "12:00",
                "--presence",
                "--mode",
                "movie",
                "--json",
            ],
            "target",
            "kino",
        ),
        (["schema"], "title", "Circadia home"),
    ],
)
def test_offline_tools(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    key: str,
    expected: object,
) -> None:
    monkeypatch.setattr(
        sys, "argv", ["circadia", "--config", "config/ambient.yml", *args]
    )
    main()
    assert json.loads(capsys.readouterr().out)[key] == expected


def test_show_prints_the_room_as_it_would_stand_in_the_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [
        "circadia",
        "--config",
        "config/ambient.yml",
        "show",
        "flur",
        "--date",
        "2026-12-12",
    ]
    monkeypatch.setattr(sys, "argv", args)
    main()
    shown = read_document("show", capsys.readouterr().out).data
    assert shown["schedule"] == {
        "06:30": "hell",
        "15:51": "warm",
        "22:00": "orientierung",
        "23:00": "orientierung",
    }
    assert shown["turn_off_after"] == "30s" and shown["pause_for"] == "30m"
    assert shown["lamps"] == {"flurlicht": {"hue": "Flurlicht"}}
    assert shown["sensors"] == {"tuer": {"zigbee": "flur/tuer", "detects": "motion"}}
    assert shown["transitions"] == {
        "enter": "0s",
        "phase_change": "15m",
        "leave": "3s",
        "warn": "0s",
    }
    assert shown["scenes"] == {
        "hell": {"brightness": 85, "warmth": 28},
        "warm": {"brightness": 40, "warmth": 67},
        "orientierung": {"brightness": 5, "warmth": 87},
    }
    with pytest.raises(SystemExit):
        monkeypatch.setattr(sys, "argv", [*args[:-3], "bad"])
        main()
    assert (
        "Unknown room bad. Automated rooms: wohnzimmer, flur" in capsys.readouterr().err
    )


def test_show_names_the_lamps_that_a_rule_sets(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["circadia", "--config", "config/zones.yml", "show", "wohnzimmer", "--json"]
    monkeypatch.setattr(sys, "argv", args)
    main()
    rules = json.loads(capsys.readouterr().out)["rules"]
    assert [(rule["at"], rule["lamps"]) for rule in rules] == [
        ("esstisch", ["pendel", "decke"]),
        ("sofa", ["stehlampe", "decke"]),
    ]


def test_show_includes_external_modes_daylight_and_hue_scenes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    aurora = "00000000-0000-4000-8000-000000000020"
    path = write_example(
        tmp_path,
        "adaptive",
        {
            "rooms/studio/hue_room": "Studio",
            "rooms/studio/hue_scenes": {"aurora": "Aurora"},
            "rooms/studio/schedule/night": "aurora",
            "ids/hue_rooms/Studio": "00000000-0000-4000-8000-000000000010",
            "ids/hue_scenes/Studio/Aurora": aurora,
        },
    )
    args = ["circadia", "--config", str(path), "show", "studio", "--json"]
    monkeypatch.setattr(sys, "argv", args)
    main()
    shown = json.loads(capsys.readouterr().out)
    assert shown["scenes"]["aurora"] == {"hue": "Aurora"}
    assert shown["contexts"]["computer"] == {
        "states": {"active": "work", "locked": None},
        "priority": 10,
        "debounce": "0s",
        "ttl": "2m",
    }
    assert shown["bright_above_lux"] == 200
    assert shown["adaptive"]["interval"] == "10s"
    assert shown["adaptive"]["phases"]["night"] == {
        "dark": {"brightness": 10, "warmth": 100},
        "bright": {"brightness": 3, "warmth": 87},
    }


def test_check_reports_every_mistake_with_its_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mistakes = {"rooms/study/turn_off_after": 120, "defaults/schedule/06:30": "brigt"}
    path = write_example(tmp_path, "circadia", mistakes)
    args = ["circadia", "--config", str(path), "check"]
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert capsys.readouterr().err == (
        'circadia.yml:14  defaults.schedule.06:30: There is no scene "brigt". Did you mean '
        '"bright"?\n'
        "circadia.yml:37  rooms.study.turn_off_after: Write a duration with its unit, for example "
        "30s, 5m or 200ms.\n"
        "2 problems to fix.\n"
    )
    monkeypatch.setattr(sys, "argv", [*args, "--json"])
    with pytest.raises(SystemExit):
        main()
    report = json.loads(capsys.readouterr().out)
    assert not report["valid"]
    assert [
        (item["file"], item["line"], item["path"]) for item in report["problems"]
    ] == [
        ("circadia.yml", 14, "defaults.schedule.06:30"),
        ("circadia.yml", 37, "rooms.study.turn_off_after"),
    ]


def test_a_missing_file_exits_with_the_next_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "circadia.yml"
    monkeypatch.setattr(sys, "argv", ["circadia", "--config", str(path), "check"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "Run circadia init to create it." in capsys.readouterr().err
