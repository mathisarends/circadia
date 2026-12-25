import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from circadia.cli import main
from circadia.config import ConfigError, load, parse
from circadia.onboarding import draft

type Invoke = Callable[..., dict[str, Any]]
_RADAR = "0x00000000000000aa"


@pytest.fixture
def snapshot() -> dict[str, Any]:
    data = json.loads(Path("examples/inventory.json").read_text(encoding="utf-8"))
    data["devices"].append(
        {"name": "Aqara FP1", "ieee": _RADAR, "capabilities": ["presence"]}
    )
    return data


@pytest.fixture
def home_path(tmp_path: Path, snapshot: dict[str, Any]) -> Path:
    path = tmp_path / "home.yml"
    path.write_text(
        draft(snapshot, "Europe/Berlin", [], compact=True).text, encoding="utf-8"
    )
    return path


@pytest.fixture
def invoke(
    home_path: Path,
    snapshot: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Invoke:
    def call(command: str, *args: str, error: bool = False) -> dict[str, Any]:
        inventory = home_path.with_suffix(".json")
        inventory.write_text(json.dumps(snapshot), encoding="utf-8")
        argv = ["circadia", "--config", str(home_path), command, *args, "--json"]
        if command != "show":
            argv.extend(["--inventory", str(inventory)])
        monkeypatch.setattr(sys, "argv", argv)
        if error:
            with pytest.raises(SystemExit) as exc:
                main()
            assert exc.value.code == 2
        else:
            main()
        return json.loads(capsys.readouterr().out)

    return call


def test_preview_assignment_move_ignore_and_restore(
    invoke: Invoke, home_path: Path
) -> None:
    before = home_path.read_bytes()
    assert not invoke("assign", "Aqara FP1", "flur", "--dry-run")["saved"]
    assert home_path.read_bytes() == before
    assert invoke("assign", "Aqara FP1", "flur")["saved"]
    assert not invoke("assign", _RADAR, "flur")["changed"]
    assert (
        "Use move" in invoke("assign", "Aqara FP1", "wohnzimmer", error=True)["error"]
    )
    assert invoke("move", "Aqara FP1", "wohnzimmer")["previous"] == "flur"
    assert "aqara_fp1" not in invoke("show", "flur")["sensors"]
    assert invoke("show", "wohnzimmer")["sensors"]["aqara_fp1"]["detects"] == "presence"
    assert invoke("ignore", "Aqara FP1")["saved"]
    assert invoke("doctor")["unassigned_sensors"] == []
    assert not invoke("sync")["notes"]
    assert invoke("assign", _RADAR, "flur")["saved"]
    assert not load(home_path).home.ignored


def test_agent_can_start_with_only_a_named_sensor(
    invoke: Invoke, snapshot: dict[str, Any]
) -> None:
    snapshot["devices"] = snapshot["devices"][-1:]
    result = invoke("init", "--assign", "Aqara FP1=flur")
    assert result["rooms"] == ["flur"]
    assert "sensors: [Aqara FP1]" in result["yaml"]
    assert parse(result["yaml"]).rooms["flur"].settings.turn_on_when == "always"


def test_full_file_keeps_its_layout(
    invoke: Invoke, home_path: Path, snapshot: dict[str, Any]
) -> None:
    home_path.write_text(draft(snapshot, "UTC", []).text, encoding="utf-8")
    invoke("move", "Wohnzimmer/Sofa", "flur")
    assert "hardware:" not in home_path.read_text(encoding="utf-8")
    assert load(home_path).home.rooms["flur"].sensors["sofa"].detects == "presence"


def test_ambiguous_names_have_candidates(
    invoke: Invoke, home_path: Path, snapshot: dict[str, Any]
) -> None:
    before = home_path.read_bytes()
    snapshot["devices"].append(
        {**snapshot["devices"][-1], "ieee": "0x00000000000000bb"}
    )
    report = invoke("assign", "Aqara FP1", "flur", error=True)
    assert report["candidates"] == [_RADAR, "0x00000000000000bb"]
    assert home_path.read_bytes() == before


def test_move_cannot_break_daylight_source(invoke: Invoke, home_path: Path) -> None:
    text = home_path.read_text(encoding="utf-8").replace(
        "  wohnzimmer:", "  wohnzimmer:\n    daylight_from: fenster"
    )
    home_path.write_text(text, encoding="utf-8")
    report = invoke("move", "Wohnzimmer/Fenster", "flur", error=True)
    assert report["problems"][0]["path"] == "rooms.wohnzimmer.daylight_from"
    assert home_path.read_text(encoding="utf-8") == text


def test_doctor_checks_hardware_without_writing(
    invoke: Invoke, home_path: Path, snapshot: dict[str, Any]
) -> None:
    before = home_path.read_bytes()
    snapshot["devices"][0]["available"] = False
    snapshot["devices"].pop(1)
    snapshot["lights"][0]["available"] = False
    snapshot["lights"].pop(1)
    report = invoke("doctor")
    living = report["rooms"][1]
    assert living["availability"] == {
        "Wohnzimmer/Eingang": "offline",
        "Wohnzimmer/Sofa": "missing",
        "Wohnzimmer/Fenster": "unknown",
    }
    assert living["lights"] == {"Stehlampe": "offline", "TV": "missing"}
    assert report["unassigned_sensors"] == [
        {"name": "Aqara FP1", "ieee": _RADAR, "detects": "presence"}
    ]
    assert home_path.read_bytes() == before


def test_sync_preserves_settings_and_renames_hardware(
    invoke: Invoke, home_path: Path, snapshot: dict[str, Any]
) -> None:
    text = home_path.read_text(encoding="utf-8").replace(
        "  flur:", "  flur:\n    profile: hallway  # quick", 1
    )
    home_path.write_text(text, encoding="utf-8")
    snapshot["rooms"][1]["name"] = "Diele"
    snapshot["devices"][3]["name"] = "Diele/Bewegung"
    snapshot["lights"][2]["name"] = "Decke"
    assert not invoke("sync", "--accept", "all", "--dry-run")["saved"]
    assert home_path.read_text(encoding="utf-8") == text
    assert invoke("sync", "--accept", "all")["saved"]
    assert invoke("sync")["proposals"] == []
    assert "profile: hallway  # quick" in home_path.read_text(encoding="utf-8")
    report = invoke("show", "flur")
    assert report["name"] == "Diele"
    assert report["lamps"]["flur"]["hue"] == "Decke"
    assert report["sensors"]["tuer"]["zigbee"] == "Diele/Bewegung"
    assert report["turn_off_after"] == "30s"


@pytest.mark.parametrize(
    ("profile", "delay"),
    [
        ("hallway", 30),
        ("bedroom", 300),
        ("living", 600),
        ("bathroom", 300),
        ("office", 900),
        ("kitchen", 180),
    ],
)
def test_room_overrides_profile_over_defaults(
    profile: str, delay: int, home_path: Path
) -> None:
    text = home_path.read_text(encoding="utf-8").replace(
        "  flur:", f"  flur:\n    profile: {profile}", 1
    )
    assert parse(text).rooms["flur"].settings.turn_off_after == delay
    override = text.replace("  flur:", "  flur:\n    turn_off_after: 7s", 1)
    assert parse(override).rooms["flur"].settings.turn_off_after == 7


def test_typo_in_sensor_list_reports_index(home_path: Path) -> None:
    broken = home_path.read_text(encoding="utf-8").replace(
        "Wohnzimmer/Sofa]", "Unknown]"
    )
    with pytest.raises(ConfigError) as exc:
        parse(broken)
    assert exc.value.problems[0].path == "rooms.wohnzimmer.sensors[2]"


def test_direct_clock_schedule_with_a_custom_scene(home_path: Path) -> None:
    text = home_path.read_text(encoding="utf-8")
    short = """timezone: Europe/Berlin
scenes:
  cosy: {brightness: 32, warmth: 64}
defaults:
  schedule:
    06:30: bright
    18:30: cosy
    23:00: dim
rooms:
  wohnzimmer:
    profile: living
    hue_room: Wohnzimmer
    sensors:
      - Wohnzimmer/Eingang
      - Wohnzimmer/Sofa
"""
    config = parse(short + "hardware:" + text.split("hardware:", 1)[1])
    assert config.home.scenes["cosy"].brightness == 32
    assert config.home.scenes["dim"].brightness == 5
    assert config.rooms["wohnzimmer"].policy.vacancy_timeout_seconds == 600


def test_doctor_finds_unautomated_rooms_and_spare_lamps(
    invoke: Invoke, snapshot: dict[str, Any]
) -> None:
    invoke("ignore", "Wohnzimmer/Sofa")
    invoke("ignore", "Wohnzimmer/Eingang")
    snapshot["lights"].append(
        {"name": "Spare", "id": "00000000-0000-4000-8000-000000000022"}
    )
    snapshot["rooms"][0]["lights"].pop(0)
    report = invoke("doctor")
    living = report["rooms"][1]
    assert not living["automated"]
    assert living["issues"] == ["no_detector", "moved_lamp: Stehlampe"]
    assert report["unassigned_lamps"][0]["name"] == "Spare"


@pytest.mark.parametrize(
    ("sensor", "room", "message"),
    [
        ("Aqara FP1", "unknown", "Unknown room"),
        ("unknown", "flur", "Unknown sensor"),
    ],
)
def test_bad_assignments_leave_file_untouched(
    invoke: Invoke, home_path: Path, sensor: str, room: str, message: str
) -> None:
    before = home_path.read_bytes()
    assert message in invoke("assign", sensor, room, error=True)["error"]
    assert home_path.read_bytes() == before
