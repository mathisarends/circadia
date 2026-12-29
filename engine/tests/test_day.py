import json
import sys
from datetime import date, time
from pathlib import Path

import pytest
from homes import example

from circadia.cli import main
from circadia.config import ConfigError, parse
from circadia.day import DayEvent, InvalidDay, simulate_day
from circadia.devices import assignment
from circadia.doctor import diagnose
from circadia.files import HomeFile
from circadia.overview import overview
from circadia.reconcile import FoundSensor, Inventory, reconcile

DAY = date(2026, 12, 12)
PLAN = """
timezone: Europe/Berlin
phases: {morning: "06:30", night: "23:00"}
presence: {devices: [phone], away_after: 20m}
defaults:
  heating: {schedule: {morning: 21, night: 18}, away: 17}
rooms:
  bad:
    heating: {schedule: {morning: 23, "09:00": 19}}
    thermostats:
      links: {zigbee: bad/links}
  schlafzimmer:
    heating: {schedule: {night: 16}}
ids:
  zigbee:
    bad/links: "0x0000000000000001"
"""


async def test_heating_only_without_hue_inherits_targets_and_keeps_cooler_rooms_cool() -> (
    None
):
    config = parse(PLAN)
    assert config.rooms == {}
    assert config.room_names == ("bad", "schlafzimmer")
    assert config.heating["bad"].thermostats == {"0x0000000000000001"}
    report = overview(config, "bad", DAY)
    assert report["heating"] == {
        "schedule": {"06:30:00": 23, "09:00:00": 19, "23:00:00": 18},
        "away": 17,
        "away_after": "20m",
        "manual_override": None,
        "lower_early": "0s",
        "thermostats": {"links": {"zigbee": "bad/links"}},
    }
    preview = await simulate_day(config, DAY, [])
    assert preview[0]["scheduled_scene"] is None
    assert preview[1]["temperature"] == 16
    assert preview[1]["heating_reason"] == "schedule"


def test_a_thermostat_with_a_light_meter_is_already_assigned() -> None:
    config = parse(PLAN)
    valve = FoundSensor(
        name="bad/links",
        ieee="0x0000000000000001",
        capabilities=("illuminance",),
        available=False,
    )
    inventory = Inventory(devices=[valve], rooms=[], lights=[])
    health = diagnose(config, inventory)
    assert health["rooms"][0]["automated"]
    assert health["rooms"][0]["issues"] == ["offline_thermostat: bad/links"]
    assert health["unassigned_sensors"] == []
    assert not reconcile(config.home, inventory).proposals
    with pytest.raises(ValueError, match="as a thermostat"):
        assignment(
            config.home, inventory, command="ignore", name="bad/links", room=None
        )


def test_saving_a_compact_home_keeps_thermostats_without_hue_rooms(
    tmp_path: Path,
) -> None:
    path = tmp_path / "circadia.yml"
    path.write_text(PLAN + "hardware: {rooms: {}, sensors: {}}\n", encoding="utf-8")
    file = HomeFile(path)
    file.change({("rooms", "bad", "name"): "Badezimmer"})
    file.drop_unused_ids()
    file.save()

    saved = HomeFile(path).config
    assert saved.home.rooms["bad"].name == "Badezimmer"
    assert saved.heating["bad"].thermostats == {"0x0000000000000001"}
    assert saved.home.ids.zigbee == {"bad/links": "0x0000000000000001"}
    assert not saved.rooms


async def test_shared_clock_tracks_short_and_long_absence_and_thermostat_turns() -> (
    None
):
    config = parse(PLAN)
    events = [
        DayEvent(kind="leave", at=time(7, 0)),
        DayEvent(kind="return", at=time(7, 10)),
        DayEvent(kind="leave", at=time(8, 10)),
        DayEvent(kind="return", at=time(17, 45)),
        DayEvent(kind="turn", room="bad", at=time(20), temperature=23.5),
    ]
    steps = await simulate_day(config, DAY, events)
    assert [
        (s["at"][11:19], s["temperature"], s["heating_reason"])
        for s in steps
        if s["room"] == "bad"
    ] == [
        ("00:00:00", 18, "schedule"),
        ("06:30:00", 23, "schedule"),
        ("08:30:00", 17, "away"),
        ("17:45:00", 19, "schedule"),
        ("20:00:00", 23.5, "manual"),
        ("23:00:00", 18, "schedule"),
    ]
    assert steps == await simulate_day(config, DAY, reversed(events))


async def test_shared_sunset_and_room_vacancy_do_not_cancel_a_heating_choice() -> None:
    config = example("comfort")
    events = [
        DayEvent(kind="visit", at=time(15), room="wohnzimmer", lux=15),
        DayEvent(kind="turn", at=time(17), room="wohnzimmer", temperature=24),
        DayEvent(kind="clear", at=time(17, 30), room="wohnzimmer"),
        DayEvent(kind="visit", at=time(17, 30), room="flur", lux=15),
    ]
    steps = await simulate_day(config, DAY, events)
    living = {s["at"][11:19]: s for s in steps if s["room"] == "wohnzimmer"}
    hall = {s["at"][11:19]: s for s in steps if s["room"] == "flur"}
    evening = next(s for s in living.values() if s["phase"] == "evening")
    assert evening["temperature"] == 22 and evening["scene"] == "abendrot"
    assert living["17:32:00"]["scene"] is None
    assert living["17:32:00"]["temperature"] == 24
    assert living["23:00:00"]["heating_reason"] == "schedule"
    assert hall["17:30:00"]["temperature"] is None
    assert hall["17:30:00"]["scene"] == "warm"
    assert hall["17:30:30"]["scene"] is None


async def test_phase_changes_without_a_heating_change_and_expired_daylight() -> None:
    config = parse(PLAN.replace('night: "23:00"', 'evening: "17:33", night: "23:00"'))
    phases = await simulate_day(config, DAY, [])
    evening = next(step for step in phases if step["phase"] == "evening")
    assert evening["at"][11:19] == "17:33:00"
    visits = await simulate_day(
        example("comfort"),
        DAY,
        [
            DayEvent(kind="visit", at=time(16, 10), room="wohnzimmer", lux=200),
        ],
    )
    living = [
        step for step in visits if step["room"] == "wohnzimmer" and "T16:" in step["at"]
    ]
    assert living[0]["lighting_reason"] == "daylight"
    assert living[1]["scene"] == "abendrot" and living[1]["at"][11:19] == "16:15:00"


async def test_spring_gap_is_skipped_for_deadlines_and_rejected_for_visits() -> None:
    config = parse(PLAN)
    spring = date(2026, 3, 29)
    steps = await simulate_day(config, spring, [DayEvent(kind="leave", at=time(1, 50))])
    assert steps[2]["at"] == "2026-03-29T03:10:00+02:00"
    assert steps[2]["away"]
    with pytest.raises(InvalidDay, match="does not exist"):
        await simulate_day(config, spring, [DayEvent(kind="leave", at=time(2, 15))])


@pytest.mark.parametrize("value", ["4", "31", "20.25", "true", "'21'"])
def test_invalid_setpoints_are_rejected(value: str) -> None:
    with pytest.raises(ConfigError, match="heating"):
        parse(PLAN.replace("morning: 23", "morning: " + value))


@pytest.mark.parametrize(
    ("before", "after", "message"),
    [
        ("morning: 23", "missing: 23", "Unknown phase"),
        ('"09:00": 19', '"06:30": 19', "Another heating entry"),
        ("{night: 16}", "{morning: skip, night: skip}", "at least one fixed start"),
        (
            "defaults:\n"
            "  heating: {schedule: {morning: 21, night: 18}, away: 17}\n"
            "rooms:\n"
            "  bad:\n"
            '    heating: {schedule: {morning: 23, "09:00": 19}}\n',
            "rooms:\n  bad:\n",
            "at least one fixed start",
        ),
        ("[phone]", "[phone, Phone]", "only once"),
        (
            "  schlafzimmer:",
            "  schlafzimmer:\n    thermostats: {right: {zigbee: bad/links}}",
            "already uses",
        ),
    ],
)
def test_heating_respects_shared_names_and_assignments(
    before: str, after: str, message: str
) -> None:
    with pytest.raises(ConfigError, match=message):
        parse(PLAN.replace(before, after))


def test_day_cli_combines_light_and_heat_in_one_record(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "circadia",
            "--config",
            "config/comfort.yml",
            "day",
            "--date",
            DAY.isoformat(),
            "--leave",
            "08:10",
            "--return",
            "17:45",
            "--visit",
            "wohnzimmer@17:45=12",
            "--turn",
            "wohnzimmer@19:00=23.5",
            "--json",
        ],
    )
    main()
    data = json.loads(capsys.readouterr().out)
    turned = next(s for s in data["steps"] if s["heating_reason"] == "manual")
    assert turned["temperature"] == 23.5 and turned["scene"] == "abendrot"
