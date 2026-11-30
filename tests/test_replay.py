import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from circadia.config import load
from circadia.replay import replay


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
        replay(load(Path("config/circadia.yaml")), path, datetime(2026, 1, 1, 12, tzinfo=UTC))
    )
    final = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert final == {
        "elapsed": 72,
        "commands": [
            ["hallway", {"action": "apply_scene", "scene": "day"}],
            ["hallway", {"action": "turn_off", "scene": None}],
        ],
    }


def test_journal_shows_the_virtual_time(capsys: pytest.CaptureFixture[str]) -> None:
    asyncio.run(
        replay(
            load(Path("config/circadia.yaml")),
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
            '{"at":5,"topic":"circadia/rooms/nope/intent","payload":{"action":"scene"}}',
            "Unknown room nope",
        ),
    ],
)
def test_invalid_frame_is_located(tmp_path: Path, second_line: str, message: str) -> None:
    path = tmp_path / "trace.jsonl"
    path.write_text(f'{{"at":5}}\n{second_line}\n')
    config = load(Path("config/circadia.yaml"))
    with pytest.raises(ValueError, match=message) as error:
        asyncio.run(replay(config, path, datetime(2026, 1, 1, 12, tzinfo=UTC)))
    assert str(error.value).startswith(f"{path}:2: ")


def test_disturbances_reach_the_engine(capsys: pytest.CaptureFixture[str]) -> None:
    asyncio.run(
        replay(
            load(Path("config/circadia.yaml")),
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
        ["study", {"action": "apply_scene", "scene": "day"}],
        ["study", {"action": "turn_off", "scene": None}],
    ]


@pytest.mark.parametrize(
    ("trace", "expected"),
    [
        # The countdown starts once the sensor is back at 60 s, without a new report.
        (
            "outage",
            [("00:01", "apply_scene", "day"), ("01:30", "turn_off", None)],
        ),
        # The request is retried at 16 s; the 30-minute pause starts with the next tick.
        (
            "scene_request",
            [
                ("00:11", "apply_scene", "evening"),
                ("00:16", "apply_scene", "evening"),
                ("30:17", "turn_off", None),
            ],
        ),
    ],
)
def test_light_recovers_from_disturbance(
    trace: str, expected: list[tuple[str, str, str | None]], capsys: pytest.CaptureFixture[str]
) -> None:
    asyncio.run(
        replay(
            load(Path("config/circadia.yaml")),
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


def test_duplicate_room_configuration_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("timezone: UTC\ntimezone: Europe/Berlin\n")
    with pytest.raises(ValueError, match="Duplicate YAML key"):
        load(path)
