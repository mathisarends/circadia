import asyncio
import json
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from homes import edited, write_example

from circadia.adapters.journal import JsonLog
from circadia.application import Engine
from circadia.calibration import review_history
from circadia.cli import main
from circadia.config import load
from circadia.domain import (
    ManualLightChangeEvent,
    OffRequestedEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.learning import start_learning
from circadia.runtime import serve
from circadia.simulation import NoPublisher, RecordingLights, VirtualClock

ROOM = "studio"
CONFIG = load(Path("config/adaptive.yaml"))
WINDOW = CONFIG.rooms[ROOM].settings.sensors["window"].zigbee
SOFA = CONFIG.rooms[ROOM].settings.sensors["sofa"].zigbee
READING = str(CONFIG.rooms[ROOM].settings.lamps["reading"].hue)


async def study(directory: Path, days_ago: int = 0) -> tuple[Engine, VirtualClock]:
    zone = ZoneInfo(CONFIG.timezone)
    day = date.today() - timedelta(days=days_ago)
    clock = VirtualClock(datetime.combine(day, time(10), tzinfo=zone), zone)
    log = JsonLog(clock)
    engine = Engine(CONFIG.policies(), clock, RecordingLights(), NoPublisher(), log)
    await start_learning(engine, CONFIG, [ROOM], directory, log)
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(True))
    for sensor in CONFIG.sensors_for(ROOM):
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, True))
    return engine, clock


async def visit(engine: Engine, clock: VirtualClock, lux: int, gap: int = 12) -> None:
    clock.seconds += 60  # Longer than a quick return
    await engine.handle(ROOM, SensorReportEvent(WINDOW, None, lux))
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    clock.seconds += 1
    await engine.handle(ROOM, SensorReportEvent(WINDOW, None, lux + 200))
    clock.seconds += 5
    await engine.handle(ROOM, SensorReportEvent(WINDOW, None, lux + 2))
    clock.seconds += 4
    await engine.handle(ROOM, SensorReportEvent(SOFA, False))
    clock.seconds += gap
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    clock.seconds += 20
    await engine.handle(ROOM, SensorReportEvent(SOFA, False))
    clock.seconds += 30
    await engine.handle(ROOM, TickEvent())


async def test_two_seasons_preview_then_apply_and_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    text = edited("adaptive").replace("\n", "\r\n")
    text = text.replace("turn_off_after: 30s", "turn_off_after: 30s  # leave delay")
    path = tmp_path / "circadia.yaml"
    path.write_bytes(text.encode("utf-8-sig"))

    def saved() -> str:
        return path.read_bytes().decode("utf-8-sig")

    assert not review_history(path, ROOM, tmp_path)["diff"]
    assert not (tmp_path / "visits.sqlite3").exists()
    for season, readings in [
        (173, (140, 142, 154, 156, 158, 600)),
        (0, (20, 138, 140, 142, 154, 156)),
    ]:
        engine, clock = await study(tmp_path, season)
        for lux in readings:
            await visit(engine, clock, lux)
    report = review_history(path, ROOM, tmp_path)
    assert report["visits"] == report["reliable_visits"] == 12
    assert report["daylight_samples"] == report["gap_samples"] == 12
    assert report["below_lux"] == 148
    assert report["hysteresis_lux"] == 15
    assert report["daylight_uncertainty_lux"] == 6
    assert report["median_contribution_lux"] == 2 and report["contribution_samples"] == 6
    assert report["median_visit_seconds"] == 42
    assert report["vacancy_seconds"] == 17 and report["gap_mad_seconds"] == 0
    assert "turn_off_after: 17s" in report["diff"] and not report["applied"]
    capsys.readouterr()
    args = ["circadia", "--config", str(path), "learn", ROOM, "--history-dir", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", args)
    main()
    preview = capsys.readouterr().out
    assert "Preview only" in preview and "turn_off_after: 17s" in preview
    assert "12 visits" in preview and "Median lamp difference" in preview
    assert saved() == text
    monkeypatch.setattr(sys, "argv", [*args, "--apply"])
    main()
    assert "Saved." in capsys.readouterr().out
    expected = text.replace(
        "dark_below_lux: 150\r\n", "dark_below_lux: 148\r\n    hysteresis_lux: 15\r\n"
    ).replace("turn_off_after: 30s", "turn_off_after: 17s")
    assert saved() == expected
    assert load(path).policies()[ROOM].vacancy_timeout_seconds == 17
    assert not review_history(path, ROOM, tmp_path)["diff"]
    raw = await asyncio.to_thread((tmp_path / "visits.sqlite3").read_bytes)
    assert WINDOW.encode() not in raw and READING.encode() not in raw
    monkeypatch.setattr(sys, "argv", [*args, "--reset"])
    main()
    assert "Deleted saved visits for studio" in capsys.readouterr().out
    assert review_history(path, ROOM, tmp_path)["visits"] == 0
    assert saved() == expected


async def test_abstain_on_sparse_noisy_and_replaced_hardware(tmp_path: Path) -> None:
    path = write_example(tmp_path, "adaptive")
    engine, clock = await study(tmp_path)
    await visit(engine, clock, 10)
    assert not review_history(path, ROOM, tmp_path, apply=True)["applied"]
    for gap in (2, 25, 3, 26, 4, 27):
        await visit(engine, clock, 15, gap)
        await visit(engine, clock, 500, gap)
    report = review_history(path, ROOM, tmp_path, apply=True)
    assert report["visits"] == 13 and not report["diff"]
    assert report["vacancy_seconds"] is None and report["below_lux"] is None
    assert "Inconsistent" in report["vacancy_reason"]
    assert "poorly constrained" in report["daylight_reason"]
    for entry, pin, identifier in (
        ("sensors/window/zigbee", "zigbee", WINDOW),
        ("lamps/reading/hue", "hue_lamps", READING),
    ):
        other = {f"rooms/{ROOM}/{entry}": "spare", f"ids/{pin}/spare": identifier[:-1] + "9"}
        write_example(tmp_path, "adaptive", other)
        assert review_history(path, ROOM, tmp_path)["visits"] == 0


@pytest.mark.parametrize(
    ("returns_after", "vacancy", "reason"),
    [
        ([5] * 6, 44, "Longest observed gap"),
        ([40] * 6, 17, "Longest observed gap"),
        ([5, 40, 40, 40, 40, 40], None, "Inconsistent"),
    ],
)
async def test_quick_returns_extend_the_observed_gap(
    tmp_path: Path, returns_after: list[int], vacancy: int | None, reason: str
) -> None:
    path = write_example(tmp_path, "adaptive")
    engine, clock = await study(tmp_path)
    for delay in returns_after:
        await visit(engine, clock, 20)
        assert engine.states[ROOM].light_on is False
        clock.seconds += delay
        await engine.handle(ROOM, SensorReportEvent(SOFA, True))
        await engine.handle(ROOM, SensorReportEvent(SOFA, False))
        clock.seconds += 30
        await engine.handle(ROOM, TickEvent())
        clock.seconds += 60
    report = review_history(path, ROOM, tmp_path)
    assert report["visits"] == 12 and report["gap_samples"] == 6
    assert report["vacancy_seconds"] == vacancy
    assert reason in report["vacancy_reason"]


async def test_return_after_a_sensor_outage_is_not_a_gap(tmp_path: Path) -> None:
    path = write_example(tmp_path, "adaptive")
    engine, clock = await study(tmp_path)
    for _ in range(6):
        await visit(engine, clock, 20)
        await engine.handle(ROOM, SensorAvailabilityEvent(SOFA, False))
        clock.seconds += 5
        await engine.handle(ROOM, SensorAvailabilityEvent(SOFA, True))
        await engine.handle(ROOM, SensorReportEvent(SOFA, True))
        await engine.handle(ROOM, SensorReportEvent(SOFA, False))
        clock.seconds += 30
        await engine.handle(ROOM, TickEvent())
        clock.seconds += 60
    assert review_history(path, ROOM, tmp_path)["vacancy_seconds"] == 17


async def test_missing_sensor_fade_manual_change_and_early_choice(tmp_path: Path) -> None:
    path = write_example(tmp_path, "adaptive")
    engine, clock = await study(tmp_path)
    await engine.handle(ROOM, SensorAvailabilityEvent(WINDOW, False))
    await visit(engine, clock, 20)
    await engine.handle(ROOM, SensorAvailabilityEvent(WINDOW, True))
    # Returning during fade-out makes a new visit unsuitable for calibration.
    for event in (None, ManualLightChangeEvent(True), OffRequestedEvent()):
        if event is not None:
            clock.seconds += 10
        await engine.handle(ROOM, SensorReportEvent(WINDOW, None, 80))
        await engine.handle(ROOM, SensorReportEvent(SOFA, True))
        if event is not None:
            clock.seconds += 2
            await engine.handle(ROOM, event)
        await engine.handle(ROOM, SensorReportEvent(SOFA, False))
        clock.seconds += 30
        await engine.handle(ROOM, TickEvent())
    report = review_history(path, ROOM, tmp_path)
    assert report["excluded"] == {"manual": 1, "unreliable": 1, "fade": 1, "choice": 1}
    assert report["daylight_samples"] == 1 and report["light_needed"] == 0
    assert not report["contribution_samples"] and not report["gap_samples"]


async def test_retention_cli_and_no_learning_from_simulated_lights(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(ValueError, match="Simulated"):
        await serve(CONFIG, simulate_lights=True, learn=[ROOM])
    engine, clock = await study(tmp_path, 370)
    await visit(engine, clock, 100)
    capsys.readouterr()
    args = [
        "circadia",
        "--config",
        "config/adaptive.yaml",
        "learn",
        ROOM,
        "--history-dir",
        str(tmp_path),
        "--json",
    ]
    monkeypatch.setattr(sys, "argv", args)
    main()
    report = json.loads(capsys.readouterr().out)
    assert report["visits"] == 0 and not report["diff"] and not report["applied"]
