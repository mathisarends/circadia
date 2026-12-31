from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from structlog.testing import capture_logs

from backend.features.home.domain import (
    Home,
    HomeChange,
    HomeRejectedError,
    Light,
    Phase,
    Point,
    Room,
    RoomId,
    RoomLight,
    RoomType,
    SunEvent,
    ViewAngle,
)
from backend.features.home.infrastructure.files import HomeFiles

_FRONT_LAMP = "00000000-0000-4000-8000-000000000005"
_FLOOR_LAMP = "00000000-0000-4000-8000-000000000010"
_NEW_SENSOR = "0x0000000000000004"
_HALLWAY = RoomId("flur")
_BEDROOM = RoomId("schlafzimmer")
_STORAGE = RoomId("abstellraum")
_EMPTY_ROOM = Room(
    id=_STORAGE,
    name="Abstellraum",
    type=RoomType.WOHNEN,
    x=6,
    z=0,
    width=2,
    depth=2,
    shape=None,
    view_angle=ViewAngle(0.5, 0.74),
    hold_seconds=300,
    lamps=(),
    sensors=(),
    applied={},
    wants_door=True,
)


@pytest.fixture
def files(tmp_path: Path) -> HomeFiles:
    return HomeFiles(tmp_path)


def _room(home: Home, room_id: str) -> Room:
    return next(room for room in home.rooms if room.id == room_id)


def _config(directory: Path) -> str:
    return (directory / "circadia.yml").read_text(encoding="utf-8")


def _floorplan(directory: Path) -> str:
    return (directory / "floorplan.yml").read_text(encoding="utf-8")


async def test_climate_sensor_is_never_an_occupancy_device(
    files: HomeFiles, tmp_path: Path
) -> None:
    await files.load()
    config = _config(tmp_path).replace(
        "sensors: [Präsenzsensor]", "sensors: [Präsenzsensor, Klima]"
    )
    config = config.replace(
        "  sensors:\n    Präsenzsensor:",
        "  sensors:\n    Klima: {alias: klima, detects: climate}\n    Präsenzsensor:",
    )
    config = config.replace(
        "  zigbee:\n", '  zigbee:\n    Klima: "0x0000000000000011"\n'
    )
    (tmp_path / "circadia.yml").write_text(config, encoding="utf-8")
    home = await files.load()
    assert files.climate_rooms == ("arbeitszimmer",)
    assert all(device.name != "Klima" for device in home.spare)
    assert len(_room(home, "arbeitszimmer").sensors) == 1


async def test_starts_with_the_sample_home(files: HomeFiles) -> None:
    home = await files.load()

    assert [phase.name for phase in home.phases] == ["Morgen", "Tag", "Abend", "Nacht"]
    assert [room.name for room in home.rooms] == [
        "Arbeitszimmer",
        "Flur",
        "Schlafzimmer",
    ]
    assert [(device.name, device.room_id) for device in home.spare] == [
        ("Stehlampe", "schlafzimmer"),
        ("Neuer Sensor", None),
    ]


async def test_a_lamp_is_shown_without_the_room_hue_needs_in_its_name(
    files: HomeFiles,
) -> None:
    bedroom = _room(await files.load(), "schlafzimmer")

    assert bedroom.lamps[0].name == "Deckenlampe"


async def test_keeps_a_home_that_already_exists(
    files: HomeFiles, tmp_path: Path
) -> None:
    await files.load()
    own = _config(tmp_path).replace(
        "hue_room: Flur\n", "hue_room: Flur\n    name: Diele\n", 1
    )
    (tmp_path / "circadia.yml").write_text(own, encoding="utf-8")

    assert _room(await HomeFiles(tmp_path).load(), "flur").name == "Diele"


async def test_renaming_a_room_only_adds_its_display_name(
    files: HomeFiles, tmp_path: Path
) -> None:
    hallway = _room(await files.load(), "flur")
    before = _config(tmp_path)
    plan = _floorplan(tmp_path)

    changed = await files.change(
        HomeChange(rooms={_HALLWAY: replace(hallway, name="Diele")})
    )

    assert _room(changed, "flur").name == "Diele"
    added = set(_config(tmp_path).splitlines()) - set(before.splitlines())
    assert added == {"    name: Diele"}
    assert set(before.splitlines()) <= set(_config(tmp_path).splitlines())
    assert _floorplan(tmp_path) == plan


async def test_the_light_of_one_lamp_is_kept_for_its_phase(
    files: HomeFiles, tmp_path: Path
) -> None:
    hallway = _room(await files.load(), "flur")
    evening = RoomLight(40, 70, {_FRONT_LAMP: Light(12.34, 90)})
    applied = {**hallway.applied, "abend": evening}

    changed = await files.change(
        HomeChange(rooms={_HALLWAY: replace(hallway, applied=applied)})
    )

    saved = _room(changed, "flur").applied
    assert saved["abend"] == RoomLight(40, 70, {_FRONT_LAMP: Light(12.3, 90)})
    assert saved["tag"] == hallway.applied["tag"]
    assert "vorn: {brightness: 12.3, warmth: 90" in _config(tmp_path)


async def test_changed_phases_are_saved_in_words(
    files: HomeFiles, tmp_path: Path
) -> None:
    home = await files.load()
    morning, day, evening, night = home.phases
    changed_phases = (
        morning,
        replace(day, start=555, fade=90),
        replace(evening, sun=SunEvent.SET),
        night,
    )

    changed = await files.change(HomeChange(phases=changed_phases))

    assert (changed.phases[1].start, changed.phases[1].fade) == (555, 90)
    assert changed.phases[2].sun is SunEvent.SET
    text = _config(tmp_path)
    assert "09:15" in text
    assert "sunset" in text


async def test_a_new_phase_needs_light_in_every_room(files: HomeFiles) -> None:
    home = await files.load()
    noon = Phase(id="mittag", name="Mittag", start=780, fade=30)
    phases = (*home.phases, noon)
    rooms = {
        room.id: replace(room, applied={**room.applied, "mittag": RoomLight(77, 11)})
        for room in home.rooms
    }

    changed = await files.change(HomeChange(phases=phases, rooms=rooms))

    assert [phase.id for phase in changed.phases] == [
        "morgen",
        "tag",
        "mittag",
        "abend",
        "nacht",
    ]
    assert _room(changed, "flur").applied["mittag"] == RoomLight(77, 11)
    with pytest.raises(HomeRejectedError, match="no light for Mittag"):
        await files.change(HomeChange(phases=phases, rooms={_HALLWAY: home.rooms[1]}))


async def test_a_removed_phase_leaves_no_light_behind(
    files: HomeFiles, tmp_path: Path
) -> None:
    home = await files.load()

    changed = await files.change(HomeChange(phases=home.phases[:-1]))

    assert [phase.id for phase in changed.phases] == ["morgen", "tag", "abend"]
    assert "nacht" not in _config(tmp_path)


async def test_a_sensor_can_move_to_another_room(files: HomeFiles) -> None:
    home = await files.load()
    hallway, bedroom = _room(home, "flur"), _room(home, "schlafzimmer")
    moved = replace(hallway.sensors[1], room_id=_BEDROOM, x=1, z=1)

    changed = await files.change(
        HomeChange(
            rooms={
                _HALLWAY: replace(hallway, sensors=hallway.sensors[:1]),
                _BEDROOM: replace(bedroom, sensors=(moved,)),
            }
        )
    )

    assert _room(changed, "schlafzimmer").sensors == (moved,)
    assert [sensor.id for sensor in _room(changed, "flur").sensors] == [
        hallway.sensors[0].id
    ]


async def test_a_found_sensor_can_be_assigned_and_taken_back(files: HomeFiles) -> None:
    home = await files.load()
    bedroom = _room(home, "schlafzimmer")
    found = next(device for device in home.spare if device.id == _NEW_SENSOR)
    placed = replace(
        home.rooms[1].sensors[0],
        id=found.id,
        name=found.name,
        room_id=_BEDROOM,
        at_door=False,
    )

    assigned = await files.change(
        HomeChange(rooms={_BEDROOM: replace(bedroom, sensors=(placed,))})
    )
    taken_back = await files.change(HomeChange(rooms={_BEDROOM: bedroom}))

    assert _room(assigned, "schlafzimmer").sensors == (placed,)
    assert _NEW_SENSOR in {device.id for device in taken_back.spare}


async def test_a_spare_lamp_can_be_placed_in_its_own_room(
    files: HomeFiles, tmp_path: Path
) -> None:
    home = await files.load()
    bedroom = _room(home, "schlafzimmer")
    lamp = replace(bedroom.lamps[0], id=_FLOOR_LAMP, name="Stehlampe", x=3, z=3)
    config = _config(tmp_path)

    changed = await files.change(
        HomeChange(rooms={_BEDROOM: replace(bedroom, lamps=(*bedroom.lamps, lamp))})
    )

    assert _room(changed, "schlafzimmer").lamps[-1] == lamp
    assert _config(tmp_path) == config


async def test_a_reshaped_room_only_changes_the_floor_plan(
    files: HomeFiles, tmp_path: Path
) -> None:
    hallway = _room(await files.load(), "flur")
    config = _config(tmp_path)
    corners = (
        Point(0, 0),
        Point(2, 0),
        Point(2, 1),
        Point(1, 1),
        Point(1, 2),
        Point(0, 2),
    )

    changed = await files.change(
        HomeChange(rooms={_HALLWAY: replace(hallway, shape=corners)})
    )

    assert _room(changed, "flur").shape == corners
    assert _config(tmp_path) == config
    assert _floorplan(tmp_path).startswith("# Where rooms, doors and devices are.")


async def test_a_room_off_the_plan_waits_with_its_light(
    files: HomeFiles, tmp_path: Path
) -> None:
    home = await files.load()
    config = _config(tmp_path)

    changed = await files.change(HomeChange(rooms={_HALLWAY: None}))

    [waiting] = changed.waiting_rooms
    assert (waiting.id, waiting.applied) == ("flur", _room(home, "flur").applied)
    assert _config(tmp_path) == config


async def test_a_room_without_hue_is_only_drawn(files: HomeFiles) -> None:
    home = await files.load()
    drawn = replace(_EMPTY_ROOM, applied=home.rooms[0].applied)

    changed = await files.change(HomeChange(rooms={_STORAGE: drawn}))

    assert _room(changed, "abstellraum").name == "Abstellraum"
    sensor = replace(home.rooms[1].sensors[0], room_id=_STORAGE)
    with pytest.raises(HomeRejectedError, match="Abstellraum has no Hue room"):
        await files.change(
            HomeChange(
                rooms={
                    _STORAGE: replace(drawn, sensors=(sensor,)),
                    _HALLWAY: replace(home.rooms[1], sensors=()),
                }
            )
        )


async def test_an_edit_in_the_file_is_noticed_once(
    files: HomeFiles, tmp_path: Path
) -> None:
    await files.load()
    assert await files.reload() is None
    edited = _config(tmp_path).replace("turn_off_after: 90s", "turn_off_after: 3m")
    (tmp_path / "circadia.yml").write_text(edited, encoding="utf-8")

    changed = await files.reload()

    assert changed is not None
    assert _room(changed, "flur").hold_seconds == 180
    assert await files.reload() is None


async def test_an_edit_is_kept_if_the_file_is_saved_again_while_it_is_read(
    files: HomeFiles, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await files.load()
    config = tmp_path / "circadia.yml"
    edited = _config(tmp_path).replace("turn_off_after: 90s", "turn_off_after: 3m")
    config.write_text(edited, encoding="utf-8")
    read_bytes = Path.read_bytes

    def read_before_the_next_save_empties_it(path: Path) -> bytes:
        content = read_bytes(path)
        if path == config:
            config.write_bytes(b"")
        return content

    with monkeypatch.context() as saving:
        saving.setattr(Path, "read_bytes", read_before_the_next_save_empties_it)
        changed = await files.reload()
    config.write_text(edited, encoding="utf-8")

    assert changed is not None
    assert _room(changed, "flur").hold_seconds == 180
    assert await files.reload() is None


async def test_day_preview_follows_the_last_valid_home(
    files: HomeFiles, tmp_path: Path
) -> None:
    await files.load()
    day = date(2026, 12, 12)
    before = await files.simulate(day, [])
    config = tmp_path / "circadia.yml"
    text = _config(tmp_path)
    config.write_text(text.replace("abend: 22", "abend: 99"), encoding="utf-8")
    assert await files.reload() is None
    assert await files.simulate(day, []) == before
    config.write_text(text.replace("abend: 22", "abend: 24"), encoding="utf-8")
    updated = await files.reload()
    assert updated is not None
    assert "flur" not in updated.heating
    assert [
        (s.minute, s.home, s.away) for s in updated.heating[RoomId("arbeitszimmer")]
    ] == [
        (0, 18, 17),
        (390, 21, 17),
        (1110, 24, 17),
        (1350, 18, 17),
    ]
    assert updated.heating[_BEDROOM][0].away == 16
    evening = next(
        step
        for step in await files.simulate(day, [])
        if step["phase"] == "abend" and step["room"] == "arbeitszimmer"
    )
    assert evening["temperature"] == 24


async def test_a_broken_edit_is_ignored_and_never_overwritten(
    files: HomeFiles, tmp_path: Path
) -> None:
    hallway = _room(await files.load(), "flur")
    broken = _config(tmp_path).replace("turn_off_after: 90s", "turn_off_after: soon")
    (tmp_path / "circadia.yml").write_text(broken, encoding="utf-8")

    with capture_logs() as logs:
        assert await files.reload() is None
    [rejected] = logs
    assert rejected["event"] == "home.reload_rejected"
    assert rejected["log_level"] == "warning"
    assert rejected["reason"].startswith("circadia.yml:")
    with pytest.raises(HomeRejectedError, match="turn_off_after"):
        await files.change(HomeChange(rooms={_HALLWAY: replace(hallway, name="Diele")}))
    assert _config(tmp_path) == broken


async def test_a_home_without_a_location_has_no_sun_times(
    files: HomeFiles, tmp_path: Path
) -> None:
    located = await files.load()
    text = _config(tmp_path).replace(
        "location: {latitude: 52.52, longitude: 13.405}\n", ""
    )
    (tmp_path / "circadia.yml").write_text(text, encoding="utf-8")

    unknown = await files.load()

    assert located.sun is not None
    assert 180 < located.sun.rise < located.sun.set < 1320
    assert unknown.sun is None


async def test_light_from_a_schedule_moves_to_its_phase_when_it_changes(
    files: HomeFiles, tmp_path: Path
) -> None:
    await files.load()
    text = _config(tmp_path)
    start = text.index("    light:\n      morgen: {brightness: 35")
    schedule = """    schedule: {morgen: cosy, tag: arbeiten, abend: dim, nacht: dim}
    scenes:
      arbeiten: {vorn: {brightness: 90, warmth: 5}}
"""
    scheduled = (
        text[:start] + schedule + text[text.index("  schlafzimmer:\n    hue_room") :]
    )
    (tmp_path / "circadia.yml").write_text(scheduled, encoding="utf-8")

    hallway = _room(await files.load(), "flur")
    assert hallway.applied["morgen"] == RoomLight(40, 63)
    assert hallway.applied["tag"].of(_FRONT_LAMP) == Light(90, 5)
    assert hallway.applied["tag"].of(hallway.lamps[0].id) == Light(0, 0)

    applied = {**hallway.applied, "abend": RoomLight(30, 70)}
    changed = await files.change(
        HomeChange(rooms={_HALLWAY: replace(hallway, applied=applied)})
    )
    assert _room(changed, "flur").applied == applied
    assert "abend: dim" not in _config(tmp_path)

    phases = tuple(phase for phase in changed.phases if phase.id != "nacht")
    await files.change(HomeChange(phases=phases))
    assert "nacht" not in _config(tmp_path)


async def test_a_waiting_room_gets_light_for_a_new_phase(files: HomeFiles) -> None:
    await files.load()
    home = await files.change(HomeChange(rooms={_HALLWAY: None}))
    noon = Phase(id="mittag", name="Mittag", start=780, fade=30)
    rooms = {
        room.id: replace(room, applied={**room.applied, "mittag": RoomLight(77, 11)})
        for room in home.rooms
    }

    changed = await files.change(HomeChange(phases=(*home.phases, noon), rooms=rooms))

    [hallway] = changed.waiting_rooms
    assert hallway.applied["mittag"] == hallway.applied["nacht"]


async def test_a_broken_floor_plan_is_reported_with_its_line(
    files: HomeFiles, tmp_path: Path
) -> None:
    await files.load()
    text = _floorplan(tmp_path).replace("type: buero", "type: garage")
    (tmp_path / "floorplan.yml").write_text(text, encoding="utf-8")

    with capture_logs() as logs:
        assert await files.reload() is None
    [rejected] = logs
    assert "floorplan.yml:5  rooms.arbeitszimmer.type" in rejected["reason"]


async def test_a_hue_variant_round_trips_with_colored_and_dark_lamps(
    files: HomeFiles, tmp_path: Path
) -> None:
    office = _room(await files.load(), "arbeitszimmer")
    assert office.hue_scenes["sunset"] == "Sonnenuntergang"
    first, second = office.lamps[:2]
    sunset = RoomLight(
        40,
        50,
        {first.id: Light(0, 0), second.id: Light(13, 0, color="#FF914D")},
        hue_base="sunset",
    )
    applied = {**office.applied, "abend": sunset}
    await files.change(HomeChange(rooms={office.id: replace(office, applied=applied)}))
    assert "brightness_factor: 0.4" in _config(tmp_path)
    assert _room(await files.load(), office.id).applied == applied
