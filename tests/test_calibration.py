import asyncio
import json
import sys
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from circadia.calibration import calibrate
from circadia.cli import main
from circadia.config import MqttSettings, load
from circadia.replay import Visit, simulate

AMBIENT = Path("config/ambient.yaml")
ROOM = "wohnzimmer"
SENSOR = "0x0000000000000004"


def observation(lux: float = 50, age: int = 5) -> dict[str, Any]:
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
    async def stream(room: str, _settings: MqttSettings) -> AsyncIterator[dict[str, Any]]:
        assert room == ROOM
        for state in states:
            yield state
        raise TimeoutError

    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    monkeypatch.setattr("circadia.calibration.room_reports", stream)


def test_preview_then_apply_to_one_room_preserves_human_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "rooms.yaml"
    original = AMBIENT.read_bytes()
    path.write_bytes(original)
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
    assert path.read_bytes() == original
    monkeypatch.setattr(sys, "argv", [*args, "--apply"])
    main()
    assert json.loads(capsys.readouterr().out)["applied"]
    result = load(path)
    assert result.policies()[ROOM].daylight == 51
    assert result.policies()[ROOM].ambient.hysteresis_lux == 6
    assert result.policies()[ROOM].ambient.sensor == SENSOR
    assert result.policies()[ROOM].ambient.max_age_seconds == 300
    assert result.rooms["flur"] == before.rooms["flur"]
    assert result.can_reload_plan_from(before)
    assert path.read_bytes() == original.replace(b"below_lux: 100", b"below_lux: 51").replace(
        b"hysteresis_lux: 15", b"hysteresis_lux: 6"
    )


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
        ({"ambient_sensor": "other"}, "Mixed"),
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
    path = tmp_path / "test.yaml"
    original = await asyncio.to_thread(AMBIENT.read_bytes)
    path.write_bytes(original)
    publish(monkeypatch, [{**observation(), **change}])
    with pytest.raises(ValueError, match=error):
        await calibrate(path, ROOM, readings=None, samples=1, timeout_seconds=2, apply=True)
    assert path.read_bytes() == original


@pytest.mark.parametrize("values", [[0], [-4], [float("inf")], [float("nan")], [1, 50, 100]])
async def test_unreliable_measurements_are_rejected(values: list[float]) -> None:
    with pytest.raises(ValueError, match="daylight|Daylight|finite"):
        await calibrate(AMBIENT, ROOM, readings=values, samples=1, timeout_seconds=1, apply=False)


@pytest.mark.parametrize("rule", ["150", "{below_lux: 150, max_age: 45s}"])
async def test_inherited_settings_are_localized_and_drive_real_decisions(
    tmp_path: Path, rule: str
) -> None:
    path = tmp_path / "rooms.yaml"
    source = await asyncio.to_thread(Path("config/circadia.yaml").read_text, encoding="utf-8")
    path.write_text(source.replace("daylight: 150", f"daylight: {rule}"), encoding="utf-8")
    before = load(path)
    await calibrate(path, "hallway", readings=[75], samples=1, timeout_seconds=1, apply=True)
    config = load(path)
    assert config.defaults == before.defaults
    assert config.policies()["study"].daylight == 150
    assert (
        config.policies()["hallway"].ambient.max_age_seconds
        == before.policies()["hallway"].ambient.max_age_seconds
    )
    now = datetime.now(UTC)
    for lux, reason in [(75, "occupied"), (76, "daylight")]:
        result = await simulate(config, "hallway", Visit(now.date(), now.time(), lux, None, False))
        assert result["reason"] == reason


async def test_concurrent_edit_wins(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "rooms.yaml"
    path.write_bytes(await asyncio.to_thread(AMBIENT.read_bytes))

    async def edit(_room: str, _settings: MqttSettings) -> AsyncIterator[dict[str, Any]]:
        path.write_text("# user edited this", encoding="utf-8")
        yield observation()

    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    monkeypatch.setattr("circadia.calibration.room_reports", edit)
    with pytest.raises(ValueError, match="changed during"):
        await calibrate(path, ROOM, readings=None, samples=1, timeout_seconds=1, apply=True)
    assert path.read_text(encoding="utf-8") == "# user edited this"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("150", "{below_lux: 51, hysteresis_lux: 5}"),
        ("{below_lux: 80}", "{hysteresis_lux: 5, below_lux: 51}"),
        ("\r\n      below_lux: 70", "\r\n      hysteresis_lux: 5\r\n      below_lux: 51"),
    ],
)
def test_targeted_yaml_update_preserves_every_other_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, before: str, after: str
) -> None:
    path = tmp_path / "home.yaml"
    source = AMBIENT.read_text(encoding="utf-8").replace("\n", "\r\n")
    field = "{below_lux: 80, max_age: 2m}"
    path.write_bytes(source.replace(field, before + "  # Flur").encode("utf-8-sig"))
    monkeypatch.setattr(
        sys,
        "argv",
        ["circadia", "--config", str(path), "calibrate", "flur", "--lux", "50", "--apply"],
    )
    main()
    expected = source.replace(field, after + "  # Flur")
    assert path.read_bytes() == expected.encode("utf-8-sig")


async def test_shared_yaml_anchor_cannot_modify_another_room(tmp_path: Path) -> None:
    path = tmp_path / "shared.yaml"
    source = await asyncio.to_thread(Path("config/circadia.yaml").read_text, encoding="utf-8")
    source = source.replace("daylight: 150", "daylight: &gate {below_lux: 150}")
    source = source.replace("  study:", "  study:\n    daylight: *gate")
    path.write_text(source, encoding="utf-8")
    with pytest.raises(ValueError, match="affect other settings"):
        await calibrate(path, "study", readings=[46], samples=1, timeout_seconds=1, apply=True)
    assert path.read_text(encoding="utf-8") == source
