import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from circadia.cli import main
from circadia.config import load, parse_config
from circadia.onboarding import draft

INVENTORY = Path("examples/inventory.json")


def inventory() -> dict[str, Any]:
    return json.loads(INVENTORY.read_text(encoding="utf-8"))


def test_import_matches_room_names_and_preserves_lamp_capabilities() -> None:
    data = inventory()
    plan = draft(data, "Europe/Berlin", [])
    config = parse_config(plan.yaml)
    assert plan.rooms == ("flur", "wohnzimmer")
    assert not plan.warnings
    assert config.rooms["wohnzimmer"].motion == ("wohnzimmer_eingang",)
    assert config.rooms["wohnzimmer"].presence == ("wohnzimmer_sofa",)
    assert config.policies()["wohnzimmer"].ambient.sensor == data["devices"][2]["ieee"]
    assert config.rooms["flur"].motion == ("flur_tuer",)
    scenes = config.model_dump(mode="json")["scenes"]
    assert scenes["wohnzimmer_abendrot"] == {"hue_scene_id": data["scenes"][0]["hue_scene_id"]}
    assert scenes["flur_night"]["flur"]["kelvin"] is None
    assert scenes["flur_night"]["flur"]["brightness"] == 5
    for records in data.values():
        records.reverse()
    assert draft(data, "Europe/Berlin", []) == plan


def test_init_review_and_exclusive_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "home/rooms.yaml"
    args = ["circadia", "init", "--inventory", str(INVENTORY), "--interactive", "--json"]
    monkeypatch.setattr(sys, "argv", [*args, "--output", str(path)])
    monkeypatch.setattr(sys, "stdin", io.StringIO("invalid\n1\n\n\n-\n"))
    main()
    result = json.loads(capsys.readouterr().out)
    assert "Unassigned" in result["warnings"][0]
    assert parse_config(result["yaml"]) == load(path)
    assert not load(path).rooms["wohnzimmer"].presence
    before = path.read_bytes()
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "already exists" in json.loads(capsys.readouterr().out)["error"]
    assert path.read_bytes() == before


def test_unmatched_and_duplicate_names_need_explicit_room_assignment() -> None:
    data = inventory()
    data["rooms"][1]["name"] = "Wohnzimmer"
    data["lights"][1]["name"] = "Stehlampe"
    with pytest.raises(ValueError, match="No usable rooms"):
        draft(data, "UTC", [])
    assignments = ["0x0000000000000001=wohnzimmer", "0x0000000000000004=wohnzimmer_2"]
    result = draft(data, "UTC", assignments)
    config = parse_config(result.yaml)
    assert config.timezone == "UTC"
    assert config.rooms["wohnzimmer"].lights == ("stehlampe", "stehlampe_2")
    assert config.rooms["wohnzimmer_2"].motion == ("flur_tuer",)
    assert len(result.warnings) == 3
    with pytest.raises(ValueError, match="Unknown or unsupported sensor"):
        draft(data, "UTC", ["typo=wohnzimmer"])
    with pytest.raises(ValueError, match="Available rooms"):
        draft(data, "UTC", ["0x0000000000000001=missing"])


def test_partial_import_never_guesses_cross_room_scene_or_lights() -> None:
    data = inventory()
    data["scenes"][0]["lights"].append(data["lights"][2]["id"])
    data["lights"][2]["dimmable"] = False
    data["devices"][0]["capabilities"].append("illuminance")
    plan = draft(data, "UTC", [])
    assert plan.rooms == ("wohnzimmer",)
    assert "wohnzimmer_abendrot" not in parse_config(plan.yaml).scenes
    assert len(plan.warnings) == 3
    assert (
        parse_config(plan.yaml).policies()["wohnzimmer"].ambient.sensor
        == data["devices"][2]["ieee"]
    )


def test_init_previews_live_discovery_without_a_config(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def discover(*, include_hue: bool) -> dict[str, Any]:
        assert include_hue
        return inventory()

    monkeypatch.setattr("circadia.cli.discover", discover)
    monkeypatch.setattr(
        sys,
        "argv",
        ["circadia", "--config", "nonexistent", "init", "--location", "52.52", "13.405"],
    )
    main()
    config = parse_config(capsys.readouterr().out)
    assert tuple(config.rooms) == ("flur", "wohnzimmer")
    assert config.phases["evening"] == "sunset"
    assert config.location and config.location.latitude == 52.52
