import json
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from homes import write_example

from circadia.cli import main
from circadia.config import MqttSettings, load, read_document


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
    monkeypatch.setattr("circadia.runtime.read_room", read)
    args = ["circadia", "--config", "config/zones.yaml", "explain", "wohnzimmer"]
    monkeypatch.setattr(sys, "argv", args)
    main()
    text = capsys.readouterr().out
    assert "stehlampe (brightness) until vacancy or clear_override" in text
    assert "decke" in text and "esstisch.tischlicht -> tischlicht" in text
    monkeypatch.setattr(sys, "argv", [*args, "--json"])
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
        (["show", "wohnzimmer", "--date", "2026-12-12", "--json"], "modes", {"movie": "kino"}),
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
    monkeypatch.setattr(sys, "argv", ["circadia", "--config", "config/ambient.yaml", *args])
    main()
    assert json.loads(capsys.readouterr().out)[key] == expected


def test_show_prints_the_room_as_it_would_stand_in_the_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["circadia", "--config", "config/ambient.yaml", "show", "flur", "--date", "2026-12-12"]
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
        "enter": "200ms",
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
    assert "Unknown room bad. Automated rooms: wohnzimmer, flur" in capsys.readouterr().err


def test_show_names_the_lamps_that_a_rule_sets(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["circadia", "--config", "config/zones.yaml", "show", "wohnzimmer", "--json"]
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
        'circadia.yaml:14  defaults.schedule.06:30: There is no scene "brigt". Did you mean '
        '"bright"?\n'
        "circadia.yaml:37  rooms.study.turn_off_after: Write a duration with its unit, for example "
        "30s, 5m or 200ms.\n"
        "2 problems to fix.\n"
    )
    monkeypatch.setattr(sys, "argv", [*args, "--json"])
    with pytest.raises(SystemExit):
        main()
    report = json.loads(capsys.readouterr().out)
    assert not report["valid"]
    assert [(item["file"], item["line"], item["path"]) for item in report["problems"]] == [
        ("circadia.yaml", 14, "defaults.schedule.06:30"),
        ("circadia.yaml", 37, "rooms.study.turn_off_after"),
    ]


def test_a_missing_file_exits_with_the_next_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "circadia.yaml"
    monkeypatch.setattr(sys, "argv", ["circadia", "--config", str(path), "check"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "Run circadia init to create it." in capsys.readouterr().err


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
