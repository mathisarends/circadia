import json
import sys
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from homes import edited, write_example

from circadia import calibration
from circadia.calibration import calibrate
from circadia.cli import main
from circadia.config import MqttSettings, load
from circadia.preview import Visit, simulate

AMBIENT = Path("config/ambient.yml")
ROOM = "wohnzimmer"
SENSOR = "0x0000000000000004"


def files_in(folder: Path) -> list[Path]:
    return list(folder.iterdir())


def observation(lux: float = 50, age: int = 5) -> dict[str, Any]:
    # smelt: ignore[tests/nondeterministic-data] -- Calibration accepts only readings that are fresh by the wall clock.
    return {
        "bridge": True,
        "online": [SENSOR],
        "light_on": False,
        "ambient_at": (datetime.now(UTC) - timedelta(seconds=age)).isoformat(),
        "ambient_sensor": SENSOR,
        "ambient_lux": lux,
        "lux": 900,
    }


def publish(monkeypatch: pytest.MonkeyPatch, states: list[dict[str, Any]]) -> None:
    async def stream(
        room: str, _settings: MqttSettings
    ) -> AsyncIterator[dict[str, Any]]:
        assert room == ROOM
        for state in states:
            yield state
        raise TimeoutError

    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    monkeypatch.setattr(calibration, "room_reports", stream)


def test_preview_then_apply_to_one_room_preserves_human_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    original = edited("ambient")
    path = write_example(tmp_path, "ambient")
    before = load(path)
    args = [
        "circadia",
        "--config",
        str(path),
        "calibrate",
        ROOM,
        "--lux",
        "48",
        "52",
        "50",
        "--json",
    ]
    monkeypatch.setattr(sys, "argv", args)
    main()
    report = json.loads(capsys.readouterr().out)
    assert report == {
        "room": ROOM,
        "samples": 3,
        "median_lux": 50,
        "previous_below_lux": 100,
        "below_lux": 51,
        "hysteresis_lux": 6,
        "applied": False,
    }
    assert path.read_text(encoding="utf-8") == original
    monkeypatch.setattr(sys, "argv", [*args, "--apply"])
    main()
    saved = json.loads(capsys.readouterr().out)
    assert saved["applied"] and saved["previous_below_lux"] == 100
    result = load(path)
    assert result.policies()[ROOM].daylight == 51
    assert result.policies()[ROOM].ambient.hysteresis_lux == 6
    assert result.policies()[ROOM].ambient.sensor == SENSOR
    assert result.policies()[ROOM].ambient.max_age_seconds == 300
    assert result.home.rooms["flur"] == before.home.rooms["flur"]
    assert path.read_text(encoding="utf-8") == original.replace(
        "dark_below_lux: 100", "dark_below_lux: 51"
    ).replace("hysteresis_lux: 15", "hysteresis_lux: 6")


async def test_live_samples_deduplicate_and_resist_one_outlier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = observation(39, 8)
    publish(monkeypatch, [{}, first, first, observation(40, 4), observation(501, 2)])
    result = await calibrate(
        AMBIENT, ROOM, readings=None, samples=3, timeout_seconds=2, apply=False
    )
    assert result["median_lux"] == 40
    assert result["below_lux"] == 41
    assert result["hysteresis_lux"] == 4


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"ambient_lux": True}, "invalid"),
        ({"ambient_at": "2021-01-01T00:00:00+00:00"}, "Stale"),
        ({"ambient_at": "2121-01-01T00:00:00+00:00"}, "future"),
        ({"ambient_sensor": "other"}, "Several sensors report daylight"),
        ({"light_on": True}, "confirmed off"),
        ({"light_on": None}, "confirmed off"),
        ({"fading_until": "now"}, "fade"),
        ({"bridge": False}, "offline"),
        ({"online": []}, "offline"),
        ({"ambient_sensor": None}, "Collected 0/1"),
    ],
)
async def test_live_ineligible_reading_never_writes(
    change: dict[str, Any], error: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = write_example(tmp_path, "ambient")
    original = path.read_bytes()
    publish(monkeypatch, [{**observation(), **change}])
    with pytest.raises(ValueError, match=error):
        await calibrate(
            path, ROOM, readings=None, samples=1, timeout_seconds=2, apply=True
        )
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    ("values", "error"),
    [
        pytest.param([0], "No useful daylight", id="dark"),
        pytest.param([-4], "finite, non-negative", id="negative"),
        pytest.param([float("inf")], "finite, non-negative", id="infinite"),
        pytest.param([float("nan")], "finite, non-negative", id="not_a_number"),
        pytest.param([1, 50, 100], "changed too much", id="unsteady"),
    ],
)
async def test_unreliable_measurements_are_rejected(
    values: list[float], error: str
) -> None:
    with pytest.raises(ValueError, match=error):
        await calibrate(
            AMBIENT, ROOM, readings=values, samples=1, timeout_seconds=1, apply=False
        )


async def test_the_measured_level_still_counts_as_dark_in_that_room_only(
    tmp_path: Path,
) -> None:
    path = write_example(tmp_path, "circadia")
    await calibrate(
        path, "hallway", readings=[75], samples=1, timeout_seconds=1, apply=True
    )
    config = load(path)
    assert config.policies()["study"].daylight == 150
    evening = datetime(2026, 1, 1, 20, tzinfo=UTC)
    for lux, reason in [(75, "occupied"), (76, "daylight")]:
        visit = Visit(
            evening.date(), evening.time(), lux=lux, mode=None, presence=False
        )
        result = await simulate(config, "hallway", visit)
        assert result["reason"] == reason


async def test_concurrent_edit_wins(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = write_example(tmp_path, "ambient")

    async def edit(
        _room: str, _settings: MqttSettings
    ) -> AsyncIterator[dict[str, Any]]:
        path.write_text("# user edited this", encoding="utf-8")
        yield observation()

    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    monkeypatch.setattr(calibration, "room_reports", edit)
    with pytest.raises(ValueError, match="changed in the meantime"):
        await calibrate(
            path, ROOM, readings=None, samples=1, timeout_seconds=1, apply=True
        )
    assert path.read_text(encoding="utf-8") == "# user edited this"
    assert files_in(tmp_path) == [path]
