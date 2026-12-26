import json
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from homes import Entries, edited, example

from circadia.config import ConfigError, Setting, home_schema, load, parse, read_text

LIVING = "rooms/wohnzimmer"
BERLIN = ZoneInfo("Europe/Berlin")
HUE_ID = "00000000-0000-4000-8000-000000000020"


def problems(text: str) -> list[str]:
    with pytest.raises(ConfigError) as error:
        parse(text)
    return [str(problem) for problem in error.value.problems]


@pytest.mark.parametrize("name", ["circadia", "ambient", "zones", "adaptive", "hue"])
def test_bundled_configurations_automate_every_room(name: str) -> None:
    config = load(Path("config") / f"{name}.yml")
    assert config.rooms.keys() == config.home.rooms.keys()
    assert all(
        room.policy.lights and room.policy.sensors for room in config.rooms.values()
    )


def test_the_checked_in_schema_matches_the_models() -> None:
    written = Path("config/circadia.schema.json").read_text(encoding="utf-8")
    assert json.loads(written) == home_schema()


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        (
            {f"{LIVING}/daylight_from": "fenter"},
            'daylight_from: There is no sensor "fenter"',
        ),
        ({f"{LIVING}/sensors/sofa/detects": "presense"}, 'Did you mean "presence"?'),
        (
            {f"{LIVING}/sensors/sofa/detects": "daylight"},
            "Name one of them in daylight_from",
        ),
        (
            {f"{LIVING}/sensors/sofa/zigbee": 5},
            "sofa.zigbee: Write the IEEE address in quotes",
        ),
        (
            {f"{LIVING}/lamps/decke/hue": "Wohnzimmer Deke"},
            'decke.hue: There is no lamp "Wohnzimmer Deke" under ids. circadia sync adds new ones.',
        ),
        (
            {f"{LIVING}/lamps/decke/hue": HUE_ID},
            "decke.hue: Write the name that Hue shows. Its ID",
        ),
        (
            {f"{LIVING}/sensors/sofa/zigbee": "0x0000000000000009"},
            "sofa.zigbee: Write the name that Zigbee2MQTT shows.",
        ),
        (
            {"rooms/flur/hue_room": "Flr"},
            'There is no Hue room "Flr" under ids. circadia sync',
        ),
        (
            {"rooms/flur/hue_room": None, "rooms/flur/hue_scenes": {"a": "A"}},
            "Name the Hue room",
        ),
        (
            {"ids/hue_lamps/Flurlicht": "abc"},
            "ids.hue_lamps.Flurlicht: Use the ID that circadia",
        ),
        ({f"{LIVING}/lamps/decke/spot": "tisch"}, '"tisch" is missing in the spots'),
        ({f"{LIVING}/max_age": 300}, "max_age: Write a duration with its unit"),
        (
            {f"{LIVING}/dark_below_lux": -1},
            "dark_below_lux: Use a light level of 0 lux or more.",
        ),
        (
            {
                f"{LIVING}/hue_scenes": {"hell": "Hell"},
                "ids/hue_scenes/Wohnzimmer/Hell": HUE_ID,
            },
            "There already is a scene hell",
        ),
        (
            {f"{LIVING}/lamps/decke/hue": "Flurlicht"},
            "rooms.flur.lamps.flurlicht: rooms.wohnzimmer.lamps.decke already uses this device.",
        ),
    ],
)
def test_a_mistake_in_the_equipment_is_explained_once(
    entries: Entries, expected: str
) -> None:
    [problem] = problems(edited("ambient", entries))
    assert expected in problem


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        (
            {"timezone": "Europe/Berln"},
            'timezone: There is no timezone "Europe/Berln". Did you',
        ),
        ({"location": None}, "phases.evening: sunset needs a location"),
        (
            {"scenes/hell/kelvin": 3000},
            'scenes.hell.kelvin: There is no setting "kelvin" here.',
        ),
        (
            {"scenes/hell/brightness": True},
            "scenes.hell.brightness: Use a number from 0 to 100.",
        ),
        (
            {"scenes/hell/color": "#FF914D"},
            "hell: Use either warmth or color, not both.",
        ),
        ({"scenes/hell/warmth": None}, "scenes.hell: Add warmth from 0 (cold) to 100"),
        ({"scenes/hell": 80}, "Write a light as {brightness: 40, warmth: 60}."),
        ({"scenes/off": {"brightness": 0}}, "scenes.off: off is reserved."),
        (
            {"defaults/schedule/day": "hel"},
            'There is no scene "hel". Did you mean "hell"?',
        ),
        ({"defaults/schedule/dawn": "hell"}, '"dawn" is neither a phase nor a time'),
        ({"defaults/schedule/23:00": "hell"}, "Another entry also starts at 23:00."),
        (
            {"defaults/turn_off_after": "0s"},
            "turn_off_after: Use a duration longer than 0s.",
        ),
        ({"defaults/vacant_after": "2m"}, "vacant_after is now called turn_off_after."),
        ({"defaults/manual_override": "until_vacant"}, "Use until_empty or a duration"),
        (
            {"defaults/transitions/leave": "-1s"},
            "leave: Write a duration with its unit",
        ),
        ({"rooms/flur": 5}, "Write the lamps and sensors of the room below it."),
        ({"defaults/lamps": {}}, 'defaults.lamps: There is no setting "lamps" here.'),
        (
            {f"{LIVING}/modes/movie": "skip"},
            "modes.movie: skip only works in a schedule.",
        ),
        (
            {f"{LIVING}/scenes/kino/lampe": {"brightness": 0}},
            'There is no lamp "lampe"',
        ),
        ({f"{LIVING}/scenes/hell": {}}, "hell is already a scene for all rooms."),
        (
            {f"{LIVING}/rules": [{"at": "sofa", "scene": "kino"}]},
            "Add spots: [sofa] to it",
        ),
        (
            {f"{LIVING}/rules": [{"at": "sofa"}]},
            "rules[0].scene: This entry is missing.",
        ),
        ({f"{LIVING}/rules": {"at": "sofa"}}, "Write a list, with a dash in front"),
        (
            {f"{LIVING}/contexts": {"tv": {"states": {"on": "film"}, "ttl": "5m"}}},
            'contexts.tv.states.on: There is no mode "film" in this room. Possible: movie.',
        ),
        (
            {
                f"{LIVING}/contexts": {
                    "tv": {"states": {"on": None}, "ttl": "5s", "debounce": "5s"}
                }
            },
            "contexts.tv: ttl must be longer than debounce.",
        ),
    ],
)
def test_a_mistake_in_the_behavior_is_explained_once(
    entries: Entries, expected: str
) -> None:
    [problem] = problems(edited("ambient", entries))
    assert expected in problem


def test_all_mistakes_show_up_at_once_with_their_lines() -> None:
    text = edited(
        "ambient",
        {
            "rooms/flur/max_age": 120,
            "scenes/warm/brightnes": 40,
            f"{LIVING}/schedule/evening": "abendrod",
        },
    )
    text = text.replace(
        'color: "#FF914D"}\n      kino:', "color: #FF914D\n      }\n      kino:"
    )
    assert problems(text) == [
        'circadia.yml:14  scenes.warm.brightnes: There is no setting "brightnes" here. Did you '
        'mean "brightness"?',
        'circadia.yml:44  rooms.wohnzimmer.schedule.evening: There is no scene "abendrod". Did '
        'you mean "abendrot"?',
        "circadia.yml:51  rooms.wohnzimmer.scenes.abendrot.tv_licht.color: The value is missing. "
        'Write the color in quotes, for example "#FF914D".',
        "circadia.yml:60  rooms.flur.max_age: Write a duration with its unit, for example 30s, 5m "
        "or 200ms.",
    ]


def test_a_missing_file_is_named(tmp_path: Path) -> None:
    with pytest.raises(
        ValueError, match=r"There is no .*circadia\.yml\. Run circadia init"
    ):
        load(tmp_path / "circadia.yml")
    with pytest.raises(ValueError, match=r"is a folder\. Use the YAML file in it\."):
        load(tmp_path)


def test_reading_the_file_keeps_its_line_endings(tmp_path: Path) -> None:
    path = tmp_path / "circadia.yml"
    path.write_bytes(b"timezone: UTC\r\nrooms: {}\r\n")
    assert read_text(path) == "timezone: UTC\r\nrooms: {}\r\n"


@pytest.mark.parametrize(
    ("entries", "missing"),
    [
        ({"rooms/flur/sensors": {}}, "motion or presence sensor"),
        ({"rooms/flur/sensors/tuer/detects": "daylight"}, "motion or presence sensor"),
        ({"rooms/flur/lamps": {}}, "lamps"),
    ],
)
def test_a_room_without_lamps_or_sensors_is_left_alone(
    entries: Entries, missing: str
) -> None:
    config = example("ambient", entries)
    assert list(config.rooms) == ["wohnzimmer"]
    [hint] = [hint for hint in config.hints if hint.path == "rooms.flur"]
    assert hint.message == f"Circadia leaves this room alone. It has no {missing}."


def test_at_least_one_room_needs_lamps_and_sensors() -> None:
    [problem] = problems(edited("ambient", {"rooms": {"keller": {}}}))
    assert "rooms: No room has both a lamp and a motion or presence sensor." in problem


def test_rooms_inherit_level_by_level_but_a_light_stays_one_value() -> None:
    config = example(
        "ambient",
        {
            "defaults/adaptive": {
                "dark": {"brightness": 80, "warmth": 60},
                "bright": {"brightness": 5, "warmth": 20},
                "interval": "20s",
            },
            "rooms/flur/adaptive": {
                "dark": {"brightness": 60, "warmth": 50},
                "bright": {"brightness": 5, "warmth": 20},
            },
            f"{LIVING}/scenes/kino/decke": {"brightness": 0},
            f"{LIVING}/bright_above_lux": 300,
            "rooms/flur/bright_above_lux": 200,
            "rooms/flur/sensors/fenster": {
                "zigbee": "Flurfenster",
                "detects": "daylight",
            },
            "ids/zigbee/Flurfenster": "0x0000000000000006",
        },
    )
    hallway, living = config.rooms["flur"], config.rooms["wohnzimmer"]
    assert hallway.policy.transitions.leave_seconds == 3
    assert hallway.policy.transitions.enter_seconds == 0
    assert hallway.policy.transitions.phase_seconds == 900
    assert living.policy.transitions.enter_seconds == 0.2
    assert hallway.policy.vacancy_timeout_seconds == 30
    assert (
        hallway.settings.adaptive is not None and living.settings.adaptive is not None
    )
    assert hallway.settings.adaptive.interval == 20
    assert hallway.settings.adaptive.dark.brightness == 60
    assert living.settings.adaptive.dark.brightness == 80


def test_lights_use_mired_steps_and_leave_unnamed_lamps_off() -> None:
    config = example(
        "ambient",
        {
            f"{LIVING}/lamps/decke/tone": "fixed",
            "scenes/hell/warmth": 0,
            f"{LIVING}/scenes/abendrot/stehlampe/warmth": 100,
            f"{LIVING}/scenes/abendrot/decke": {"brightness": 12},
        },
    )
    room = config.rooms["wohnzimmer"]
    lamps = [
        room.settings.lamps[name].hue for name in ("stehlampe", "tv_licht", "decke")
    ]

    def recipe(name: str) -> list[Setting]:
        scene = room.scenes[name]
        assert isinstance(scene, dict)
        return [scene[lamp] for lamp in lamps]

    assert recipe("hell") == [Setting(85, 6500), Setting(85, 6500), Setting(85)]
    assert recipe("abendrot") == [
        Setting(35, 2000),
        Setting(20, color="#FF914D"),
        Setting(12),
    ]
    assert recipe("kino") == [Setting(0), Setting(10, color="#FF914D"), Setting(0)]
    assert recipe("off") == [Setting(0)] * 3


def test_hints_name_what_is_probably_not_intended() -> None:
    config = example(
        "zones",
        {
            f"{LIVING}/lamps/decke/tone": "fixed",
            f"{LIVING}/rules": [
                {"at": "sofa", "scene": "leselicht"},
                {
                    "at": "sofa",
                    "scene": "leselicht",
                    "after": "10s",
                    "phases": ["evening"],
                },
            ],
            f"{LIVING}/scenes/abend/wand": None,
        },
    )
    hints = [hint.message for hint in config.hints]
    assert (
        "Lamps that a scene does not name stay off, here pendel, decke, wand." in hints
    )
    assert "decke has a fixed tone. Only its brightness counts." in hints
    assert "An earlier rule always wins over this one." in hints


@pytest.mark.parametrize(
    ("schedule", "scene"),
    [
        pytest.param({"evening": "skip"}, "hell", id="phase"),
        pytest.param({"evening": "warm", "22:00": "skip"}, "warm", id="fixed_time"),
    ],
)
def test_a_skipped_entry_keeps_the_scene_before_it(
    schedule: dict[str, str], scene: str
) -> None:
    policy = example("ambient", {"rooms/flur/schedule": schedule}).policies()["flur"]
    assert policy.scene_at(datetime(2026, 12, 12, 22, 30, tzinfo=BERLIN)) == scene


def test_every_phase_needs_a_scene_in_every_room() -> None:
    [first, second] = problems(edited("ambient", {"phases/lunch": "12:00"}))
    assert "wohnzimmer.schedule.lunch: There is no scene for the phase lunch" in first
    assert "flur.schedule.lunch: There is no scene for the phase lunch" in second


def test_a_schedule_of_solar_phases_needs_a_fixed_time() -> None:
    entries = {"rooms/flur/schedule": {"day": "skip", "night": "skip"}}
    [problem] = problems(edited("ambient", entries))
    assert "flur.schedule: The schedule needs an entry with a fixed time." in problem


def test_the_phase_clock_is_shared_by_rooms_with_other_scenes() -> None:
    config = load(Path("config/ambient.yml"))
    phase_at = config.phase_clock()
    assert phase_at(datetime(2026, 12, 12, 12, tzinfo=BERLIN)) == "day"
    assert phase_at(datetime(2026, 12, 12, 17, tzinfo=BERLIN)) == "evening"
    assert phase_at(datetime(2026, 6, 21, 17, tzinfo=BERLIN)) == "day"
    assert phase_at(datetime(2026, 12, 12, 23, tzinfo=BERLIN)) == "night"


def test_comments_and_layout_do_not_count_as_a_change() -> None:
    text = edited("ambient")
    config = parse(text)
    assert config.same_as(parse(f"# New comment\n{text}".replace(" 5m", " 300s")))
    assert not config.same_as(parse(text.replace(" 5m", " 7m")))


def test_named_phases_follow_local_sunset_and_room_times() -> None:
    config = load(Path("config/ambient.yml"))
    living = config.policies()["wohnzimmer"]
    winter = living.schedule_on(date(2026, 12, 12))
    summer = living.schedule_on(date(2026, 6, 21))
    assert winter[0] == (time(6, 30), "hell")
    assert winter[1][1] == "abendrot"
    assert winter[1][0] < time(17) < summer[1][0]
    assert living.scene_at(datetime(2026, 12, 12, 2, tzinfo=BERLIN)) == "orientierung"
    assert living.scene_at(datetime(2026, 12, 12, 22, tzinfo=BERLIN)) == "abendrot"
    assert (
        config.policies()["flur"].scene_at(datetime(2026, 12, 12, 22, tzinfo=BERLIN))
        == "orientierung"
    )


def test_polar_days_without_sunset_keep_the_fixed_times() -> None:
    config = example("ambient", {"location": {"latitude": 78.22, "longitude": 15.65}})
    living = config.policies()["wohnzimmer"]
    fixed_times = ((time(6, 30), "hell"), (time(23), "orientierung"))
    assert living.schedule_on(date(2026, 12, 12)) == fixed_times
    assert living.schedule_on(date(2026, 6, 21)) == fixed_times


PHASE_LIGHT: Entries = {
    "phases/evening": {"at": "18:30", "name": "Abend", "fade": "75m"},
    "rooms/flur/light": {
        "day": {"brightness": 85, "warmth": 0},
        "evening": {
            "brightness": 40,
            "warmth": 100,
            "lamps": {"flurlicht": {"brightness": 20, "warmth": 100}},
        },
    },
}


def test_a_room_can_set_its_light_directly_for_each_phase() -> None:
    hallway = example("ambient", PHASE_LIGHT).rooms["flur"]
    lamp = hallway.settings.lamps["flurlicht"].hue

    def light_at(hour: int) -> object:
        scene = hallway.scenes[
            hallway.policy.scene_at(datetime(2026, 12, 12, hour, tzinfo=BERLIN))
        ]
        assert isinstance(scene, dict)
        return scene[lamp]

    assert light_at(12) == Setting(85, 6500)
    assert light_at(19) == Setting(20, 2000)
    assert light_at(23) == Setting(5, 2198)


def test_the_fade_of_a_phase_wins_over_the_fade_of_the_room() -> None:
    policies = example("ambient", PHASE_LIGHT).policies()
    living, hallway = policies["wohnzimmer"].transitions, policies["flur"].transitions
    evening, day, late = (
        datetime(2026, 12, 12, hour, tzinfo=BERLIN) for hour in (19, 12, 22)
    )
    assert living.phase_seconds_at(evening) == 75 * 60
    assert hallway.phase_seconds_at(day) == 15 * 60
    own_entry_at_ten = hallway.phase_seconds_at(late)
    assert own_entry_at_ten == 15 * 60


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        (
            {"rooms/flur/light/brunch": {"brightness": 5, "warmth": 5}},
            'no phase "brunch"',
        ),
        (
            {"rooms/flur/light/evening/lamps/decke": {"brightness": 0}},
            'no lamp "decke"',
        ),
        (
            {"rooms/flur/light/evening": {"brightness": 40}},
            "light.evening: Add warmth from 0",
        ),
        (
            {"rooms/flur/light/evening": "warm"},
            "Write a light as {brightness: 40, warmth: 60}",
        ),
        ({"rooms/flur/schedule/evening": "warm"}, "light already sets evening"),
        (
            {"phases/evening": {"fade": "5m"}},
            "phases.evening.at: This entry is missing.",
        ),
        ({"phases/evening": {"at": "late"}}, "Use a local time such as 22:00"),
        ({"phases/evening": 5}, "Write a phase as evening: 18:30"),
    ],
)
def test_a_mistake_in_the_phase_light_is_explained_once(
    entries: Entries, expected: str
) -> None:
    [problem] = problems(edited("ambient", {**PHASE_LIGHT, **entries}))
    assert expected in problem


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"base": "missing"}, "no Hue scene"),
        (
            {"brightness": 60, "brightness_factor": 0.3},
            "Use either brightness or brightness_factor",
        ),
        ({"brightness_factor": -0.5}, "brightness_factor"),
        ({"brightness_factor": 1.1}, "brightness_factor"),
        ({"brightness": 0}, "brightness"),
        ({"dynamic": True, "lamps": {"decke": "off"}}, "Dynamic scenes"),
        ({"dynamic": True, "brightness_factor": 0.5}, "Dynamic scenes"),
        ({"lamps": {"unknown": "off"}}, "no lamp"),
        ({"adaptive": True}, "Configure adaptive"),
    ],
)
def test_invalid_hue_options(options: Entries, message: str) -> None:
    text = edited(
        "ambient",
        {
            f"{LIVING}/hue_scenes": {"sunset": "Sunset"},
            "ids/hue_scenes/Wohnzimmer/Sunset": HUE_ID,
            f"{LIVING}/scenes/kino": {"base": "sunset", **options},
        },
    )
    with pytest.raises(ConfigError, match=message):
        parse(text)
