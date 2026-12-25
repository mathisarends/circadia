import asyncio
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest
from z2mify.testing import binary, numeric

from circadia.config import load
from circadia.replay import replay


async def test_skipped_zigbee_entries_include_topic_without_payload(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(logging.getLogger("z2mify"), "propagate", False)
    path = tmp_path / "invalid.jsonl"
    path.write_text(
        '{"at":0,"topic":"zigbee2mqtt/bridge/devices","payload":[{"bad":"secret"}]}'
    )
    await replay(
        load(Path("config/circadia.yml")), path, datetime(2026, 1, 1, tzinfo=UTC)
    )
    printed = capsys.readouterr()
    lines = printed.out.splitlines()
    record = json.loads(lines[0])
    assert (
        record["kind"] == "invalid_payload"
        and record["topic"] == "zigbee2mqtt/bridge/devices"
    )
    assert "secret" not in lines[0] and json.loads(lines[-1])["commands"] == []
    assert printed.err == ""


def test_repeated_motion_extends_the_deadline_but_a_lux_update_does_not(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = load(Path("config/circadia.yml"))
    motion = binary("occupancy", value_on="ON", value_off="OFF")
    device = {
        "friendly_name": "pir",
        "ieee_address": next(iter(config.sensors_for("hallway"))),
        "definition": {
            "exposes": [{**motion, "property": "moving"}, numeric("illuminance")]
        },
    }
    trace = [
        {"at": 0, "topic": "zigbee2mqtt/bridge/devices", "payload": [device]},
        {"at": 0, "topic": "zigbee2mqtt/bridge/state", "payload": "online"},
        {"at": 0, "topic": "zigbee2mqtt/pir/availability", "payload": "online"},
        {
            "at": 1,
            "topic": "zigbee2mqtt/pir",
            "payload": {"moving": "ON", "illuminance": 2},
        },
        {"at": 12, "topic": "zigbee2mqtt/pir", "payload": {"moving": "ON"}},
        {"at": 20, "topic": "zigbee2mqtt/pir", "payload": {"illuminance": 3}},
        {"at": 60},
    ]
    path = tmp_path / "trace.jsonl"
    path.write_text("\n".join(json.dumps(frame) for frame in trace))
    asyncio.run(replay(config, path, datetime(2026, 1, 1, 12, tzinfo=UTC)))
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [
        (
            record["elapsed"],
            record["event"]["active"],
            record["state"]["vacancy_deadline"],
        )
        for record in records
        if record.get("event_type") == "SensorReportEvent"
    ] == [(1, True, 31), (12, True, 42), (20, None, 42)]


def test_motion_at_exact_deadline_precedes_timer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    trace = Path("examples/hallway.jsonl").read_text().splitlines()
    trace[-1:] = [
        '{"at":42,"topic":"zigbee2mqtt/hall_pir","payload":{"occupancy":true}}',
        '{"at":72}',
    ]
    path = tmp_path / "trace.jsonl"
    path.write_text("\n".join(trace))
    asyncio.run(
        replay(
            load(Path("config/circadia.yml")),
            path,
            datetime(2026, 1, 1, 12, tzinfo=UTC),
        )
    )
    final = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert final == {
        "elapsed": 72,
        "commands": [
            ["hallway", {"action": "apply_scene", "scene": "bright"}],
            ["hallway", {"action": "turn_off", "scene": None}],
        ],
    }


def test_journal_shows_the_virtual_time(capsys: pytest.CaptureFixture[str]) -> None:
    asyncio.run(
        replay(
            load(Path("config/circadia.yml")),
            Path("examples/hallway.jsonl"),
            datetime.fromisoformat("2026-01-01T13:00:00+01:00"),
        )
    )
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    commands = [
        (record["at"], record["command"]["action"])
        for record in records
        if record.get("kind") == "command"
    ]
    assert commands == [
        ("2026-01-01T12:00:01+00:00", "apply_scene"),
        ("2026-01-01T12:00:42+00:00", "turn_off"),
    ]


@pytest.mark.parametrize(
    ("second_line", "message"),
    [
        ('{"at":4}', "ordered by elapsed seconds"),
        ('{"at":5,"topic":"x"}', "both topic and payload"),
        ('{"at":5,"lights":"available","manual":{"room":"study"}}', "only one of"),
        ('{"at":5,"manual":{"room":"nope"}}', "Unknown room nope"),
        (
            '{"at":5,"connectivity":{"room":"study","light":"nope","online":false}}',
            "Unknown light nope",
        ),
        (
            '{"at":5,"connectivity":{"room":"study","light":"desk","online":"false"}}',
            "valid boolean",
        ),
        (
            '{"at":5,"topic":"circadia/rooms/nope/intent","payload":{"action":"scene"}}',
            "Unknown room nope",
        ),
    ],
)
def test_invalid_frame_is_located(
    tmp_path: Path, second_line: str, message: str
) -> None:
    path = tmp_path / "trace.jsonl"
    path.write_text(f'{{"at":5}}\n{second_line}\n')
    config = load(Path("config/circadia.yml"))
    with pytest.raises(ValueError, match=message) as error:
        asyncio.run(replay(config, path, datetime(2026, 1, 1, 12, tzinfo=UTC)))
    assert str(error.value).startswith(f"{path}:2: ")


def test_disturbances_reach_the_engine(capsys: pytest.CaptureFixture[str]) -> None:
    asyncio.run(
        replay(
            load(Path("config/circadia.yml")),
            Path("examples/disturbances.jsonl"),
            datetime(2026, 1, 1, 12, tzinfo=UTC),
        )
    )
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    timeline = [
        (record["at"][14:19], record["kind"], record.get("event_type"))
        for record in records[:-1]
        if record["kind"] != "state" or record["event_type"] == "ManualLightChangeEvent"
    ]
    assert timeline == [
        ("00:02", "command", None),
        ("00:02", "light_error", None),
        ("00:07", "command", None),
        ("00:20", "state", "ManualLightChangeEvent"),
        ("02:30", "command", None),
    ]
    assert records[-1]["commands"] == [
        ["study", {"action": "apply_scene", "scene": "bright"}],
        ["study", {"action": "turn_off", "scene": None}],
    ]


async def test_switches_keep_the_first_visit_dark_and_restore_the_new_phase_on_return(
    capsys: pytest.CaptureFixture[str],
) -> None:
    await replay(
        load(Path("config/ambient.yml")),
        Path("examples/switches.jsonl"),
        datetime.fromisoformat("2026-12-12T22:58:00+01:00"),
    )
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [
        (row["at"][11:19], row["command"]["action"], row["command"]["scene"])
        for row in records
        if row.get("kind") == "command"
    ] == [
        ("21:58:01", "apply_scene", "abendrot"),
        ("21:58:21", "turn_off", None),
        ("22:03:30", "apply_scene", "orientierung"),
        ("22:03:41", "apply_scene", "orientierung"),
    ]
    assert [row["elapsed"] for row in records if row.get("reason") == "vacant"] == [325]


def test_unpowered_hallway_bulb_waits_for_a_stable_connection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    trace = Path("examples/hallway.jsonl").read_text().splitlines()
    lamp = {"room": "hallway", "light": "ceiling"}
    trace[3:] = [
        json.dumps({"at": 0, "connectivity": {**lamp, "online": False}}),
        trace[3],
        json.dumps({"at": 3, "connectivity": {**lamp, "online": True}}),
        '{"at":3,"topic":"zigbee2mqtt/hall_pir","payload":{"occupancy":true}}',
        '{"at":5}',
    ]
    path = tmp_path / "trace.jsonl"
    path.write_text("\n".join(trace))
    asyncio.run(
        replay(
            load(Path("config/circadia.yml")),
            path,
            datetime(2026, 1, 1, 12, tzinfo=UTC),
        )
    )
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [
        (row["at"][11:19], row["kind"])
        for row in records
        if row.get("kind") in ("command", "light_error")
    ] == [("12:00:01", "command"), ("12:00:01", "light_error"), ("12:00:04", "command")]
    assert records[-1]["commands"] == [
        ["hallway", {"action": "apply_scene", "scene": "bright"}]
    ]


@pytest.mark.parametrize(
    ("trace", "expected"),
    [
        pytest.param(
            "outage",
            [("00:01", "apply_scene", "bright"), ("01:30", "turn_off", None)],
            id="countdown_starts_when_the_sensor_is_back",
        ),
        pytest.param(
            "scene_request",
            [
                ("00:11", "apply_scene", "warm"),
                ("00:16", "apply_scene", "warm"),
                ("30:17", "turn_off", None),
            ],
            id="pause_starts_with_the_tick_after_the_retry",
        ),
    ],
)
def test_light_recovers_from_disturbance(
    trace: str,
    expected: list[tuple[str, str, str | None]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    asyncio.run(
        replay(
            load(Path("config/circadia.yml")),
            Path(f"examples/{trace}.jsonl"),
            datetime(2026, 1, 1, 12, tzinfo=UTC),
        )
    )
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    commands = [
        (record["at"][14:19], record["command"]["action"], record["command"]["scene"])
        for record in records
        if record.get("kind") == "command"
    ]
    assert commands == expected
