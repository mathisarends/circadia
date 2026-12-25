import io
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from circadia.cli import main
from circadia.config import Home, load, parse, read_document
from circadia.onboarding import draft
from circadia.reconcile import Comparison, Inventory, reconcile

type Inspect = Callable[..., dict[str, Any]]

FLOOR_LAMP = "00000000-0000-4000-8000-000000000001"
NEW_ID = "00000000-0000-4000-8000-0000000000aa"
DOOR = "0x0000000000000001"
NEW_ADDRESS = "0x00000000000000aa"


def inventory() -> dict[str, Any]:
    return json.loads(Path("examples/inventory.json").read_text(encoding="utf-8"))


def home() -> Home:
    return parse(draft(inventory(), "Europe/Berlin", []).text).home


def compare(data: dict[str, Any], *assignments: str) -> Comparison:
    return reconcile(home(), Inventory.model_validate(data), assignments=assignments)


def found(comparison: Comparison) -> dict[str, dict[tuple[str, ...], object]]:
    return {item.key: dict(item.changes) for item in comparison.proposals}


def test_an_unchanged_home_has_no_proposals() -> None:
    assert compare(inventory()) == Comparison((), ())


def test_a_new_lamp_and_a_removed_one_are_proposed() -> None:
    data = inventory()
    data["lights"][0] = {"name": "Leselampe", "id": NEW_ID, "temperature": False}
    data["rooms"][0]["lights"][0] = NEW_ID
    data["scenes"] = []
    assert found(compare(data)) == {
        "wohnzimmer.lamps.leselampe": {
            ("rooms", "wohnzimmer", "lamps", "leselampe"): {
                "hue": "Leselampe",
                "tone": "fixed",
            },
            ("ids", "hue_lamps", "Leselampe"): NEW_ID,
        },
        "wohnzimmer.lamps.stehlampe": {
            ("rooms", "wohnzimmer", "lamps", "stehlampe"): None
        },
        "wohnzimmer.hue_scenes.abendrot": {
            ("rooms", "wohnzimmer", "hue_scenes", "abendrot"): None
        },
    }


def test_a_lamp_moves_with_its_hue_room() -> None:
    data = inventory()
    data["rooms"][0]["lights"].remove(FLOOR_LAMP)
    data["rooms"][1]["lights"].append(FLOOR_LAMP)
    [proposal] = [
        item for item in compare(data).proposals if item.key.startswith("flur")
    ]
    assert (
        proposal.message == 'Hue has moved the lamp "Stehlampe" here from wohnzimmer.'
    )
    assert proposal.changes == {
        ("rooms", "wohnzimmer", "lamps", "stehlampe"): None,
        ("rooms", "flur", "lamps", "stehlampe"): {"hue": "Stehlampe"},
    }


def test_a_removed_lamp_takes_its_own_light_with_it() -> None:
    reading = {"stehlampe": {"brightness": 5, "warmth": 90}}
    light = {"evening": {"brightness": 40, "warmth": 60, "lamps": reading}}
    drafted = read_document("home", draft(inventory(), "Europe/Berlin", []).text)
    lit = drafted.with_value(("rooms", "wohnzimmer", "light"), light)
    data = inventory()
    data["lights"] = [light for light in data["lights"] if light["id"] != FLOOR_LAMP]
    comparison = reconcile(parse(lit.text).home, Inventory.model_validate(data))
    assert found(comparison)["wohnzimmer.lamps.stehlampe"] == {
        ("rooms", "wohnzimmer", "lamps", "stehlampe"): None,
        ("rooms", "wohnzimmer", "light", "evening", "lamps", "stehlampe"): None,
    }


def test_a_recreated_hue_room_is_recognized_by_its_lamps() -> None:
    data = inventory()
    old = data["rooms"][0]["id"]
    data["rooms"][0] = {**data["rooms"][0], "id": NEW_ID, "name": "Stube"}
    data["scenes"][0]["room"] = NEW_ID
    assert old != NEW_ID
    assert found(compare(data))["wohnzimmer.hue_room"] == {
        ("rooms", "wohnzimmer", "hue_room"): "Stube",
        ("ids", "hue_rooms", "Stube"): NEW_ID,
    }


def test_a_sensor_goes_to_the_room_in_its_name_or_to_the_assigned_one() -> None:
    data = inventory()
    data["devices"].append(
        {"name": "Flur/Garderobe", "ieee": NEW_ADDRESS, "capabilities": ["occupancy"]}
    )
    data["devices"].append(
        {"name": "0xbb", "ieee": "0x00000000000000bb", "capabilities": ["presence"]}
    )
    by_name = compare(data)
    assert found(by_name) == {
        "flur.sensors.garderobe": {
            ("rooms", "flur", "sensors", "garderobe"): {
                "zigbee": "Flur/Garderobe",
                "detects": "motion",
            },
            ("ids", "zigbee", "Flur/Garderobe"): NEW_ADDRESS,
        }
    }
    [note] = by_name.notes
    assert "Add --assign 0x00000000000000bb=ROOM." in note
    assigned = compare(data, "0x00000000000000bb=wohnzimmer")
    assert not assigned.notes
    assert any(key.startswith("wohnzimmer.sensors.") for key in found(assigned))


@pytest.mark.parametrize(
    ("name", "assigned"),
    [
        ("Flur Garderobe", True),
        ("Flur/Garderobe", True),
        ("Flur West/Garderobe", False),
    ],
)
def test_only_a_complete_room_name_matches_before_a_slash(
    name: str, assigned: bool
) -> None:
    data = inventory()
    data["devices"].append(
        {"name": name, "ieee": NEW_ADDRESS, "capabilities": ["occupancy"]}
    )
    proposals = found(compare(data))
    assert list(proposals) == (["flur.sensors.garderobe"] if assigned else [])


def test_hue_scenes_that_share_a_name_in_their_room_stay_out() -> None:
    data = inventory()
    data["scenes"].append({**data["scenes"][0], "hue_scene_id": NEW_ID})
    assert compare(data) == Comparison(
        (), ('wohnzimmer: Several Hue scenes are called "Abendrot", so they stay out.',)
    )


@pytest.fixture
def path(tmp_path: Path) -> Path:
    drafted = tmp_path / "circadia.yml"
    text = draft(inventory(), "Europe/Berlin", []).text
    drafted.write_text(text, encoding="utf-8", newline="")
    return drafted


@pytest.fixture
def sync(
    path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Inspect:
    def run(data: dict[str, Any], *args: str, answers: str = "") -> dict[str, Any]:
        saved = path.with_name("inventory.json")
        saved.write_text(json.dumps(data), encoding="utf-8")
        command = ["circadia", "--config", str(path), "sync", "--inventory", str(saved)]
        monkeypatch.setattr(sys, "argv", [*command, "--json", *args])
        monkeypatch.setattr(sys, "stdin", io.StringIO(answers))
        capsys.readouterr()
        main()
        return json.loads(capsys.readouterr().out)

    return run


def with_new_lamp() -> dict[str, Any]:
    data = inventory()
    data["lights"].append({"name": "Leselampe", "id": NEW_ID})
    data["rooms"][0]["lights"].append(NEW_ID)
    return data


def test_sync_only_writes_what_is_accepted(sync: Inspect, path: Path) -> None:
    before = path.read_text(encoding="utf-8")
    key = "wohnzimmer.lamps.leselampe"
    proposals = [{"key": key, "message": 'New lamp "Leselampe".'}]
    assert sync(with_new_lamp()) == {"saved": [], "proposals": proposals, "notes": []}
    assert path.read_text(encoding="utf-8") == before
    assert sync(with_new_lamp(), "--accept", key) == {
        "saved": [key],
        "proposals": [],
        "notes": [],
    }
    lines = before.splitlines()
    lamp = lines.index("      tv: {hue: TV}") + 1
    pin = lines.index("    TV: 00000000-0000-4000-8000-000000000002") + 1
    assert path.read_text(encoding="utf-8").splitlines() == [
        *lines[:lamp],
        "      leselampe: {hue: Leselampe}",
        *lines[lamp:pin],
        f"    Leselampe: {NEW_ID}",
        *lines[pin:],
    ]
    assert sync(with_new_lamp())["proposals"] == []


def test_ignored_hardware_stays_out_of_later_comparisons(
    sync: Inspect, path: Path
) -> None:
    key = "wohnzimmer.lamps.leselampe"
    assert sync(with_new_lamp(), "--ignore", key)["saved"] == [key]
    assert sync(with_new_lamp())["proposals"] == []
    config = load(path)
    assert str(config.home.ignored["wohnzimmer_lamps_leselampe"].hue) == NEW_ID
    assert "leselampe" not in config.home.rooms["wohnzimmer"].lamps


def test_interactive_sync_asks_about_every_proposal(sync: Inspect, path: Path) -> None:
    data = with_new_lamp()
    data["rooms"].append(
        {"name": "Bad", "id": "00000000-0000-4000-8000-0000000000bb", "lights": []}
    )
    report = sync(data, "--interactive", answers="y\ni\n")
    assert len(report["saved"]) == 2 and report["proposals"] == []
    assert sync(data)["proposals"] == []
    home_of_rooms = load(path).home
    assert len(home_of_rooms.ignored) == 1


def test_sync_refuses_to_remove_a_lamp_that_a_scene_names(
    sync: Inspect, path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = path.read_text(encoding="utf-8")
    scene = "    scenes: {kino: {stehlampe: {brightness: 5, warmth: 90}}}\n"
    text = before.replace(
        "      abendrot: Abendrot\n", "      abendrot: Abendrot\n" + scene
    )
    path.write_text(text, encoding="utf-8", newline="")
    data = inventory()
    data["lights"] = [light for light in data["lights"] if light["id"] != FLOOR_LAMP]
    with pytest.raises(SystemExit):
        sync(data, "--accept", "all")
    [problem] = json.loads(capsys.readouterr().out)["problems"]
    assert problem["path"] == "rooms.wohnzimmer.scenes.kino.stehlampe"
    with pytest.raises(SystemExit):
        sync(data, "--accept", "typo")
    assert "There is no proposal typo." in json.loads(capsys.readouterr().out)["error"]
    assert path.read_text(encoding="utf-8") == text


def test_sync_follows_new_names_and_drops_the_old_ones(
    sync: Inspect, path: Path
) -> None:
    data = inventory()
    data["lights"][0]["name"] = "Leselampe"
    data["devices"][0]["name"] = "Wohnzimmer/Tür"
    data["rooms"][0]["name"] = "Stube"
    data["scenes"][0]["name"] = "Sonnenuntergang"
    assert sync(data)["proposals"] == [
        {"key": "wohnzimmer.name", "message": 'Hue calls this room "Stube".'},
        {
            "key": "wohnzimmer.hue_room",
            "message": 'Hue now calls the room "Wohnzimmer" "Stube".',
        },
        {
            "key": "wohnzimmer.lamps.stehlampe",
            "message": 'Hue now calls "Stehlampe" "Leselampe".',
        },
        {
            "key": "wohnzimmer.sensors.eingang",
            "message": 'Zigbee2MQTT now calls "Wohnzimmer/Eingang" "Wohnzimmer/Tür".',
        },
    ]
    sync(data, "--accept", "all")
    assert sync(data)["proposals"] == []
    home = load(path).home
    living = home.rooms["wohnzimmer"]
    assert str(living.hue_room) == data["rooms"][0]["id"]
    assert str(living.lamps["stehlampe"].hue) == FLOOR_LAMP
    assert living.sensors["eingang"].zigbee == DOOR
    assert str(living.hue_scenes["abendrot"]) == data["scenes"][0]["hue_scene_id"]
    assert list(home.ids.hue_rooms) == ["Flur", "Stube"]
    assert list(home.ids.hue_lamps) == ["Flur", "TV", "Leselampe"]
    assert list(home.ids.hue_scenes) == ["Stube"]
    assert list(home.ids.hue_scenes["Stube"]) == ["Sonnenuntergang"]
    assert "Wohnzimmer/Eingang" not in home.ids.zigbee
    assert "Wohnzimmer/Tür" in home.ids.zigbee


def test_a_new_scene_name_is_followed_within_its_room(
    sync: Inspect, path: Path
) -> None:
    data = inventory()
    data["scenes"][0]["name"] = "Sonnenuntergang"
    key = "wohnzimmer.hue_scenes.abendrot"
    message = 'Hue now calls "Abendrot" "Sonnenuntergang".'
    assert sync(data)["proposals"] == [{"key": key, "message": message}]
    sync(data, "--accept", key)
    assert load(path).home.ids.hue_scenes == {
        "Wohnzimmer": {"Sonnenuntergang": UUID(data["scenes"][0]["hue_scene_id"])}
    }


def test_sync_drops_the_ids_of_removed_hardware(sync: Inspect, path: Path) -> None:
    data = inventory()
    data["lights"] = [light for light in data["lights"] if light["id"] != FLOOR_LAMP]
    data["rooms"][0]["lights"].remove(FLOOR_LAMP)
    data["scenes"] = []
    sync(data, "--accept", "all")
    text = path.read_text(encoding="utf-8")
    assert "Stehlampe" not in text and "Abendrot" not in text
    assert "\n  hue_scenes:" not in text, "The whole list of scenes under ids goes."
    assert sync(data)["proposals"] == []


def test_sync_says_when_a_room_is_no_longer_automated(
    sync: Inspect, path: Path
) -> None:
    data = inventory()
    data["devices"] = [
        device for device in data["devices"] if not device["name"].startswith("Flur")
    ]
    report = sync(data, "--accept", "flur.sensors.tuer")
    [note] = report["notes"]
    assert note.startswith("rooms.flur: Circadia leaves this room alone.")
    assert list(load(path).rooms) == ["wohnzimmer"]


def test_accepting_everything_settles_a_new_room(sync: Inspect, path: Path) -> None:
    data = inventory()
    data["rooms"].append(
        {"name": "Küche", "id": NEW_ID, "lights": [NEW_ID[:-2] + "bb"]}
    )
    data["lights"].append({"name": "Küche Herd", "id": NEW_ID[:-2] + "bb"})
    data["devices"].append(
        {
            "name": "Küche/Radar",
            "ieee": NEW_ADDRESS,
            "capabilities": ["presence", "illuminance"],
        }
    )
    sync(data, "--accept", "all")
    assert sync(data)["proposals"] == []
    config = load(path)
    kitchen = config.home.rooms["kueche"]
    assert kitchen.name == "Küche" and kitchen.dark_below_lux == 100
    assert list(kitchen.lamps) == ["herd"] and list(kitchen.sensors) == ["radar"]
    assert (
        config.policies()["kueche"].scene_at(datetime(2026, 12, 12, 20, tzinfo=UTC))
        == "cosy"
    )
