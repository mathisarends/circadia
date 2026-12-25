from pathlib import Path

import pytest

from circadia.config import ConfigError, read_document, render, save

TEXT = """\
# Kept comment
rooms:
  flur:   # Entrance
    max_age: "2m"
    lamps:
      ceiling: {hue: a, spot: door}  # Flush mounted
      wall:
        hue: b

  # Upstairs
  bad: {name: Bad}
"""


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize(
    ("place", "value", "before", "after"),
    [
        ("rooms/flur/max_age", "5m", '"2m"', "5m"),
        ("rooms/flur/lamps/ceiling/spot", "wall", "spot: door", "spot: wall"),
        ("rooms/flur/lamps/ceiling/tone", "fixed", "door}", "door, tone: fixed}"),
        (
            "rooms/flur/lamps/wall/spot",
            "door",
            "hue: b\n",
            "hue: b\n        spot: door\n",
        ),
        (
            "rooms/flur/lamps/floor",
            {"hue": "c"},
            "hue: b\n",
            "hue: b\n      floor: {hue: c}\n",
        ),
        (
            "rooms/bad/spots",
            ["tub", "sink"],
            "name: Bad}",
            "name: Bad, spots: [tub, sink]}",
        ),
        (
            "rooms/flur/sensors/door",
            {"zigbee": "0x1", "detects": "motion"},
            "hue: b\n",
            'hue: b\n    sensors:\n      door: {zigbee: "0x1", detects: motion}\n',
        ),
        (
            "ignored",
            {"tv": {"hue": "d"}},
            "{name: Bad}\n",
            "{name: Bad}\nignored:\n  tv: {hue: d}\n",
        ),
    ],
)
def test_setting_an_entry_keeps_every_other_byte(
    place: str, value: object, before: str, after: str, newline: str
) -> None:
    text = TEXT.replace("\n", newline)
    document = read_document("circadia.yml", text).with_value(
        tuple(place.split("/")), value
    )
    assert TEXT.count(before) == 1
    assert document.text == TEXT.replace(before, after).replace("\n", newline)


@pytest.mark.parametrize(
    ("place", "removed"),
    [
        ("rooms/flur/max_age", '    max_age: "2m"\n'),
        ("rooms/flur/lamps/ceiling/hue", "hue: a, "),
        ("rooms/flur/lamps/ceiling/spot", ", spot: door"),
        ("rooms/flur/lamps/wall", "      wall:\n        hue: b\n"),
        ("rooms/bad", "  bad: {name: Bad}\n"),
    ],
)
def test_removing_an_entry_keeps_every_other_byte(place: str, removed: str) -> None:
    document = read_document("circadia.yml", TEXT).without(tuple(place.split("/")))
    assert document.text == TEXT.replace(removed, "")


def test_removing_the_last_entry_leaves_an_empty_one() -> None:
    document = read_document("circadia.yml", TEXT).without(
        ("rooms", "flur", "lamps", "wall", "hue")
    )
    assert document.text == TEXT.replace("wall:\n        hue: b\n", "wall: {}\n")


def test_setting_an_entry_keeps_its_key_as_written() -> None:
    document = read_document("circadia.yml", '"06:30": bright\n').with_value(
        ("06:30",), "dim"
    )
    assert document.text == '"06:30": dim\n'


@pytest.mark.parametrize(
    ("scalar", "value"),
    [
        ("null", None),
        ("~", None),
        ("", None),
        ("true", True),
        ("false", False),
        ("40", 40),
        ("-1.5", -1.5),
    ],
)
def test_null_booleans_and_decimal_numbers_are_values(
    scalar: str, value: object
) -> None:
    assert read_document("circadia.yml", f"key: {scalar}\n").data == {"key": value}


@pytest.mark.parametrize(
    "scalar",
    [
        "06:30",
        "18:30",
        "off",
        "on",
        "yes",
        "True",
        "0x00158d0001a2b3c4",
        "007",
        "1e3",
        "2m",
    ],
)
def test_times_words_and_addresses_stay_text_without_quotes(scalar: str) -> None:
    assert read_document("circadia.yml", f"22:00: {scalar}\n").data == {"22:00": scalar}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a: 1\nc: 3  # three\nd: 4\n", "a: 1\nb: 2\nc: 3  # three\nd: 4\n"),
        ("a:\n  x: 1\n\nc: 3\n", "a:\n  x: 1\nb: 2\n\nc: 3\n"),
        ("c: 3\n", "b: 2\nc: 3\n"),
        ("{c: 3, d: 4}\n", "{b: 2, c: 3, d: 4}\n"),
        ("{d: 4, a: 1, c: 3}\n", "{d: 4, a: 1, b: 2, c: 3}\n"),
    ],
)
def test_a_new_entry_goes_where_the_order_of_keys_puts_it(
    text: str, expected: str
) -> None:
    document = read_document("circadia.yml", text).with_value(
        ("b",), 2, ("a", "b", "c", "d")
    )
    assert document.text == expected


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "a: 1\nb:\n  c: 2\n  c: 3\n",
            "circadia.yml:4  b.c: This entry is already on line 3.",
        ),
        ("a: [\n", "circadia.yml:2  This is not valid YAML"),
        ("- a\n", 'circadia.yml:1  Expected entries such as "rooms:".'),
        ("? [a, b]\n: 1\n", "circadia.yml:1  Use plain text as a key."),
    ],
)
def test_broken_yaml_names_the_line(text: str, message: str) -> None:
    with pytest.raises(ConfigError) as error:
        read_document("circadia.yml", text)
    assert str(error.value).startswith(message)


def test_aliases_are_refused() -> None:
    with pytest.raises(ConfigError) as error:
        read_document("circadia.yml", "a: &shared {b: 1}\nc: *shared\n")
    assert str(error.value).startswith(
        "circadia.yml:2  This is not valid YAML: Aliases are not supported."
    )


def test_rendered_text_reads_back_unchanged() -> None:
    data = {
        "name": "Küche: groß",
        "number": 52.520008,
        "whole": 40.0,
        "words": ["off", "true", "null", "18:30", "007", "#FF914D", ""],
        "rules": [{"at": "sofa", "after": "10s"}, {"at": "door"}],
        "empty": {},
        "nothing": None,
        "deep": {"a": {"b": {"c": {"d": 1}}}},
    }
    assert read_document("circadia.yml", render(data)).data == data


def test_saving_refuses_files_changed_in_the_meantime(tmp_path: Path) -> None:
    path = tmp_path / "circadia.yml"
    path.write_bytes(b"a: 1\n")
    save(path, b"a: 1\n", "a: 2\n")
    assert path.read_bytes() == b"a: 2\n"
    with pytest.raises(ValueError, match="changed in the meantime"):
        save(path, b"a: 1\n", "a: 3\n")
    assert path.read_bytes() == b"a: 2\n"
    assert list(tmp_path.iterdir()) == [path]
