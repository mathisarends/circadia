import io
import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from circadia.cli import hardware, main
from circadia.config import HueScene, load, parse
from circadia.onboarding import draft

INVENTORY = Path("examples/inventory.json")


def inventory() -> dict[str, Any]:
    return json.loads(INVENTORY.read_text(encoding="utf-8"))


def test_import_matches_room_names_and_preserves_lamp_capabilities() -> None:
    data = inventory()
    files = draft(data, "Europe/Berlin", [])
    assert files.rooms == ("flur", "wohnzimmer")
    assert not files.warnings
    config = parse(files.text)
    living, hallway = config.home.rooms["wohnzimmer"], config.home.rooms["flur"]
    assert {name: sensor.detects for name, sensor in living.sensors.items()} == {
        "eingang": "motion",
        "fenster": "daylight",
        "sofa": "presence",
    }
    assert (
        living.name == "Wohnzimmer" and str(living.hue_room) == data["rooms"][0]["id"]
    )
    assert list(living.lamps) == ["stehlampe", "tv"]
    assert [sensor.detects for sensor in hallway.sensors.values()] == ["motion"]
    assert hallway.lamps["flur"].tone == "fixed"
    scene = UUID(data["scenes"][0]["hue_scene_id"])
    assert config.rooms["wohnzimmer"].scenes["abendrot"] == HueScene(scene)
    assert config.policies()["wohnzimmer"].ambient.sensor == data["devices"][2]["ieee"]
    for records in data.values():
        records.reverse()
    assert draft(data, "Europe/Berlin", []) == files


def test_init_review_and_exclusive_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "my/home.yml"
    args = [
        "circadia",
        "init",
        "--inventory",
        str(INVENTORY),
        "--interactive",
        "--json",
    ]
    monkeypatch.setattr(sys, "argv", [*args, "--output", str(path)])
    monkeypatch.setattr(sys, "stdin", io.StringIO("invalid\n1\n\n\n-\n"))
    main()
    result = json.loads(capsys.readouterr().out)
    assert "has no room. Add --assign 0x0000000000000002=ROOM" in result["warnings"][0]
    assert result["rooms"] == ["flur", "wohnzimmer"]
    assert path.read_text(encoding="utf-8") == result["yaml"]
    assert "sofa" not in load(path).home.rooms["wohnzimmer"].sensors
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "already exists" in json.loads(capsys.readouterr().out)["error"]
    assert path.read_text(encoding="utf-8") == result["yaml"]


def test_unmatched_names_need_explicit_room_assignment() -> None:
    data = inventory()
    data["rooms"][0]["name"] = "Stube"
    data["rooms"][1]["name"] = "Diele"
    with pytest.raises(ValueError, match="No usable rooms"):
        draft(data, "UTC", [])
    assignments = ["0x0000000000000001=stube", "0x0000000000000004=diele"]
    result = draft(data, "UTC", assignments)
    config = parse(result.text)
    assert config.timezone == "UTC"
    assert list(config.home.rooms["diele"].sensors) == ["tuer"]
    assert len([note for note in result.warnings if "has no room" in note]) == 2
    with pytest.raises(ValueError, match="Not a new sensor: typo"):
        draft(data, "UTC", ["typo=stube"])
    with pytest.raises(ValueError, match="Available rooms"):
        draft(data, "UTC", ["0x0000000000000001=missing"])


def test_lamps_that_share_a_name_in_hue_add_their_room() -> None:
    data = inventory()
    for light in data["lights"]:
        light["name"] = "Lampe"
    config = parse(draft(data, "UTC", []).text)
    assert list(config.home.rooms["wohnzimmer"].lamps) == ["lampe", "lampe_2"]
    assert {name: str(light) for name, light in config.home.ids.hue_lamps.items()} == {
        "Lampe (Flur)": data["lights"][2]["id"],
        "Lampe (Wohnzimmer)": data["lights"][0]["id"],
        "Lampe (Wohnzimmer) 2": data["lights"][1]["id"],
    }


def test_hue_rooms_that_share_a_name_stay_out() -> None:
    data = inventory()
    data["rooms"][1]["name"] = "Wohnzimmer"
    with pytest.raises(ValueError, match='Several Hue rooms are called "Wohnzimmer"'):
        draft(data, "UTC", [])


def test_partial_import_never_guesses_cross_room_scene_or_lights() -> None:
    data = inventory()
    data["scenes"][0]["lights"].append(data["lights"][2]["id"])
    data["lights"][2]["dimmable"] = False
    data["devices"][0]["capabilities"].append("illuminance")
    files = draft(data, "UTC", [])
    assert files.rooms == ("wohnzimmer",)
    assert list(files.warnings) == [
        'flur: "Flur" cannot be dimmed, so it stays out.',
        'wohnzimmer: The Hue scene "Abendrot" also controls other devices, so it stays out.',
        "flur: Circadia leaves this room alone. It has no lamps.",
    ]
    config = parse(files.text)
    assert "abendrot" not in config.rooms["wohnzimmer"].scenes
    assert config.policies()["wohnzimmer"].ambient.sensor == data["devices"][2]["ieee"]


def test_a_room_without_a_light_level_turns_on_at_any_time() -> None:
    data = inventory()
    data["devices"] = [data["devices"][0]]
    files = draft(data, "UTC", [])
    assert parse(files.text).policies()["wohnzimmer"].daylight is None
    assert (
        "wohnzimmer: No sensor measures light, so the lamps also turn on by day."
        in (files.warnings)
    )


def test_init_previews_live_discovery_without_a_config(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def discover(*, include_hue: bool) -> dict[str, Any]:
        assert include_hue
        return inventory()

    monkeypatch.setattr(hardware, "discover", discover)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "circadia",
            "--config",
            "nonexistent",
            "init",
            "--location",
            "52.52",
            "13.405",
        ],
    )
    main()
    config = parse(capsys.readouterr().out)
    assert tuple(config.rooms) == ("flur", "wohnzimmer")
    assert config.home.phases["evening"].at == "sunset"
    assert config.home.location and config.home.location.latitude == 52.52
