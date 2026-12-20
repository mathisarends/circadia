"""Exercise the local history without a real bridge."""

import asyncio
import json
import sqlite3
import sys
import threading
from collections.abc import Iterable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from homes import example, write_example
from z2mify.transport import Message

from circadia.adapters.history_store import Entry, EventStore
from circadia.adapters.journal import JsonLog
from circadia.adapters.offline import NoPublisher, RecordingLights, VirtualClock
from circadia.adapters.recording import Recorder, recording
from circadia.adapters.zigbee_history import Packet, ZigbeeHistory
from circadia.application import Engine
from circadia.cli import main
from circadia.config import Config, load
from circadia.domain import (
    ApplyScene,
    LightAvailabilityEvent,
    ManualLightChangeEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.history import History

START = datetime(2026, 12, 13, 22, 59, 20, tzinfo=UTC)
ROOM = "hallway"


def home(folder: Path) -> Config:
    return example("circadia", {"history": {"path": (folder / "test.db").as_posix(), "keep": "1d"}})


def clock() -> VirtualClock:
    return VirtualClock(START, ZoneInfo("Europe/Berlin"))


def test_history_is_opt_in() -> None:
    config = load(Path("config/circadia.yaml"))
    with pytest.raises(ValueError, match="disabled"):
        History(config)


@pytest.mark.parametrize(
    "keep",
    [
        pytest.param("0d", id="zero"),
        pytest.param("1.5d", id="fraction"),
        pytest.param(3, id="number"),
        pytest.param("7", id="missing_unit"),
    ],
)
def test_keep_is_in_whole_days(keep: object) -> None:
    with pytest.raises(ValueError, match="keep"):
        example("circadia", {"history": {"path": "test.db", "keep": keep}})


async def test_batch_is_off_loop_and_flushes_on_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = home(tmp_path)
    main_thread = threading.get_ident()
    connect = sqlite3.connect
    threads: list[int] = []

    def track(database: str, *, uri: bool) -> sqlite3.Connection:
        threads.append(threading.get_ident())
        return connect(database, uri=uri)

    monkeypatch.setattr(sqlite3, "connect", track)
    async with recording(config, clock()) as recorder:
        assert recorder is not None
        for number in range(50):
            recorder.record("config_reloaded", "", number=number)
        assert not threads
    assert len(threads) == 1 and threads[0] != main_thread
    with closing(connect(tmp_path / "test.db")) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
        assert db.execute("SELECT COUNT(*) FROM events").fetchone() == (50,)


async def test_restart_expiry_room_erasure_and_pending_batch(tmp_path: Path) -> None:
    config = home(tmp_path)
    now = clock()
    history = History(config)
    async with recording(config, now) as recorder:
        assert recorder is not None
        recorder.record("light_error", ROOM, error="expired")
        now.seconds = 2
        recorder.record("light_error", ROOM, error="keep")
        recorder.record("light_error", "study", error="also keep")
    now.seconds += 86400
    async with recording(config, now) as recorder:
        assert recorder is not None
        recorder.record("light_error", "study", error="new")
    rows = list(history.events())
    assert [row["payload"]["error"] for row in rows] == ["keep", "also keep", "new"]
    assert [row["id"] for row in rows] == [2, 3, 4]
    pending_batch = Recorder(config, now)
    pending_batch.record("manual", ROOM, event=ManualLightChangeEvent(True))
    assert await asyncio.to_thread(history.forget, ROOM) == 1
    pending_batch.record("light_error", ROOM, error="after erasure")
    stop = asyncio.Event()
    stop.set()
    await asyncio.wait_for(pending_batch.run(stop), 10)
    assert [row["id"] for row in history.events(room=ROOM)] == [5]
    assert history.forget() == 3
    assert list(history.events()) == []
    with pytest.raises(ValueError, match="No recorded event"):
        history.explain(4)


async def test_daily_purge_runs_even_if_no_more_messages_arrive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = home(tmp_path)
    now = clock()
    append = EventStore.append
    loop = asyncio.get_running_loop()
    flushed = asyncio.Event()

    def batch(
        store: EventStore, entries: Iterable[Entry], *, purge_before: datetime | None
    ) -> None:
        append(store, entries, purge_before=purge_before)
        loop.call_soon_threadsafe(flushed.set)

    monkeypatch.setattr(EventStore, "append", batch)
    async with recording(config, now) as recorder:
        assert recorder is not None
        recorder.record("config_reloaded", "")
        await asyncio.wait_for(flushed.wait(), 10)
        flushed.clear()
        now.seconds = 86401
        await asyncio.wait_for(flushed.wait(), 10)
    history = History(config)
    assert list(history.events()) == []


async def test_queue_overflow_records_a_gap_and_keeps_recent_events(tmp_path: Path) -> None:
    config = home(tmp_path)
    async with recording(config, clock()) as recorder:
        assert recorder is not None
        for number in range(4100):
            recorder.record("config_reloaded", "", number=number)
    history = History(config)
    rows = list(history.events())
    assert rows[0]["payload"]["number"] == 4
    assert rows[-2]["payload"]["number"] == 4099
    assert rows[-1]["kind"] == "gap" and rows[-1]["payload"]["dropped"] == 4
    assert history.snapshot(START)["last_gap"] == rows[-1]["at"]


async def test_storage_failure_leaves_lighting_operational(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config = home(tmp_path)
    now = clock()
    lamps = RecordingLights()
    await asyncio.to_thread((tmp_path / "test.db").mkdir)
    async with recording(config, now) as recorder:
        log = JsonLog(now, recorder)
        engine = Engine(config.policies(), now, lamps, NoPublisher(), log)
        sensor = next(iter(config.sensors_for(ROOM)))
        await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(True))
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, True))
        await engine.handle(ROOM, SensorReportEvent(sensor, True))
    assert "Cannot write history" in caplog.text
    assert lamps.commands == [(ROOM, ApplyScene("dim"))]


async def test_report_counts_each_confirmed_shutoff_once_across_iso_weeks(tmp_path: Path) -> None:
    config = home(tmp_path)
    now = clock()
    sensor = next(iter(config.sensors_for(ROOM)))
    async with recording(config, now) as recorder:
        assert recorder is not None
        log = JsonLog(now, recorder)
        engine = Engine(config.policies(), now, RecordingLights(), NoPublisher(), log)
        await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(True))
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, True))
        await engine.handle(ROOM, SensorReportEvent(sensor, True))
        now.seconds = 30
        await engine.handle(ROOM, TickEvent())
        now.seconds = 50
        recorder.observe(ROOM, SensorReportEvent(sensor, True))
        recorder.observe(ROOM, SensorReportEvent(sensor, True))
        recorder.observe("study", ManualLightChangeEvent(False))
    history = History(config)
    assert history.statistics() == [
        {
            "room": ROOM,
            "week": "2026-W50",
            "shutoffs": 1,
            "false_shutoffs": 1,
            "manual_corrections": 0,
        },
        {
            "room": "study",
            "week": "2026-W51",
            "shutoffs": 0,
            "false_shutoffs": 0,
            "manual_corrections": 1,
        },
    ]
    assert history.statistics(room=ROOM, within_seconds=19)[0]["false_shutoffs"] == 0
    assert history.statistics(end=START + timedelta(seconds=40))[0]["false_shutoffs"] == 1


def test_export_scopes_the_inventory_and_replays_a_midday_range(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_example(
        tmp_path, "circadia", {"history": {"path": (tmp_path / "test.db").as_posix()}}
    )
    config = load(path)
    now = clock()
    lamp = str(config.lights_for(ROOM)[0])
    frames = [json.loads(line) for line in Path("examples/hallway.jsonl").read_text().splitlines()]
    frames[0]["payload"].append({"friendly_name": "other", "ieee_address": "0x0000000000000002"})

    async def record() -> None:
        async with recording(config, now) as recorder:
            assert recorder is not None
            for frame in frames[:-1]:
                now.seconds = frame["at"]
                packet = Message(
                    frame["topic"],
                    json.dumps(frame["payload"]).encode(),
                    frame.get("retained", False),
                )
                recorder.record("packet", "", message=packet)
            now.seconds = 43
            recorder.observe(ROOM, LightAvailabilityEvent(lamp, False))
            recorder.observe(ROOM, LightAvailabilityEvent(lamp, True))
            recorder.observe(ROOM, ManualLightChangeEvent(False, lamp, frozenset({"power"})))
            recorder.observe("study", ManualLightChangeEvent(True))

    asyncio.run(record())
    start = (START + timedelta(seconds=1)).isoformat()
    end = (START + timedelta(seconds=50)).isoformat()
    command = ["circadia", "--config", str(path)]
    monkeypatch.setattr(
        sys, "argv", [*command, "history", "export", "--room", ROOM, "--from", start, "--to", end]
    )
    main()
    trace = capsys.readouterr().out
    assert "other" not in trace and "study" not in trace
    exported = [json.loads(line) for line in trace.splitlines()]
    assert [frame["at"] for frame in exported] == [0, 0, 0, 0, 11, 42, 42, 42, 49]
    assert exported[5]["connectivity"] == {"room": ROOM, "light": "ceiling", "online": False}
    assert exported[7]["manual"]["properties"] == ["power"]
    assert exported[-1] == {"at": 49}
    trace_file = tmp_path / "trace.jsonl"
    trace_file.write_text(trace, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [*command, "replay", str(trace_file), "--start", start])
    main()
    replayed = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert [command["action"] for _, command in replayed["commands"]] == ["apply_scene", "turn_off"]


@pytest.mark.parametrize(
    ("kind", "payload", "error"),
    [
        ("devices", {"payload": {}, "retained": True}, "valid list"),
        ("zigbee", {"topic": "pir", "payload": {}, "retained": "false"}, "valid boolean"),
        ("zigbee", {"topic": "pir", "payload": {}}, "valid boolean"),
        ("zigbee", {"topic": None, "payload": {}, "retained": False}, "topic"),
        ("connectivity", {"light": "ceiling", "online": "false"}, "valid boolean"),
        ("manual", {"light": "ceiling", "unexpected": True}, "unexpected"),
    ],
)
def test_export_rejects_malformed_recorded_messages(
    tmp_path: Path, kind: str, payload: dict[str, object], error: str
) -> None:
    history = History(home(tmp_path))
    store = EventStore(tmp_path / "test.db")
    store.append([Entry(START, ROOM, kind, json.dumps(payload))], purge_before=None)
    with pytest.raises(ValueError, match=error):
        list(history.export(START, START + timedelta(seconds=1)))


def test_export_preserves_explicit_nulls_and_omits_unset_fields(tmp_path: Path) -> None:
    history = History(home(tmp_path))
    store = EventStore(tmp_path / "test.db")
    manual = {"on": None, "properties": ["power", "brightness"]}
    store.append([Entry(START, ROOM, "manual", json.dumps(manual))], purge_before=None)

    frames = list(history.export(START, START + timedelta(seconds=1)))
    assert frames == [
        {"at": 0, "manual": {"room": ROOM, "on": None, "properties": ["brightness", "power"]}},
        {"at": 1},
    ]


async def test_invalid_observation_records_a_gap_and_keeps_the_rest_of_the_batch(
    tmp_path: Path,
) -> None:
    config = home(tmp_path)
    async with recording(config, clock()) as recorder:
        assert recorder is not None
        recorder.record("sensor", ROOM, event=TickEvent())
        recorder.observe(ROOM, ManualLightChangeEvent(False))
    history = History(config)
    manual, gap = history.events()
    assert manual["kind"] == "manual" and manual["payload"]["on"] is False
    assert gap["kind"] == "gap" and gap["payload"]["dropped"] == 1


def test_retention_preserves_decoder_setup_until_room_erasure(tmp_path: Path) -> None:
    config = home(tmp_path)
    history = History(config)
    store = EventStore(tmp_path / "test.db")
    frames = [json.loads(line) for line in Path("examples/hallway.jsonl").read_text().splitlines()]
    entries = []
    for kind, frame in zip(
        ("devices", "bridge", "availability", "zigbee", "zigbee"), frames[:-1], strict=True
    ):
        frame.setdefault("retained", False)
        at = START + timedelta(seconds=frame.pop("at"))
        entries.append(Entry(at, "" if kind == "bridge" else ROOM, kind, json.dumps(frame)))
    cutoff = START + timedelta(seconds=10)
    end = cutoff + timedelta(minutes=1)
    store.append(entries, purge_before=cutoff)
    assert [row["kind"] for row in history.events()] == ["zigbee"]
    exported = list(history.export(cutoff, end, ROOM))
    assert [frame["topic"] for frame in exported[:-1]] == [frame["topic"] for frame in frames[:4]]
    assert exported[-2]["at"] == 2
    assert history.forget(ROOM) == 1
    assert "hall_pir" not in json.dumps(list(history.export(cutoff, end)))


def test_availability_that_arrives_before_the_device_list_is_kept(tmp_path: Path) -> None:
    config = home(tmp_path)
    lines = Path("examples/hallway.jsonl").read_text().splitlines()
    devices, _, availability = [json.loads(line) for line in lines[:3]]
    zigbee = ZigbeeHistory()

    def kinds(frame: dict[str, object]) -> list[str]:
        message = Message(str(frame["topic"]), json.dumps(frame["payload"]).encode(), True)
        entries = zigbee.receive(config, Packet(START, 0, message, None))
        return [entry.kind for entry in entries if entry.room == ROOM]

    assert kinds(availability) == []
    assert kinds(devices) == ["devices", "availability"]


def test_history_rejects_an_unknown_schema_and_invalid_range(tmp_path: Path) -> None:
    config = home(tmp_path)
    history = History(config)
    store = EventStore(tmp_path / "test.db")
    store.append([Entry(START, ROOM, "manual", "{}")], purge_before=None)
    with closing(sqlite3.connect(tmp_path / "test.db")) as db:
        db.execute("PRAGMA user_version=123")
    with pytest.raises(ValueError, match="Unsupported history"):
        history.forget()
    with pytest.raises(ValueError, match="offset"):
        history.snapshot(datetime(2026, 1, 1))
    with pytest.raises(ValueError, match="later"):
        history.export(START, START)


def test_a_lamp_keeps_unreported_values_and_swaps_white_for_color(tmp_path: Path) -> None:
    history = History(home(tmp_path))
    white = {"lamp": "ceiling", "on": True, "brightness": 40.0, "kelvin": 2700}
    red = {"lamp": "ceiling", "on": None, "brightness": None, "color": "#ff0000"}
    later = START + timedelta(seconds=1)
    entries = [
        Entry(START, ROOM, "hue", json.dumps(white)),
        Entry(later, ROOM, "hue", json.dumps(red)),
    ]
    EventStore(tmp_path / "test.db").append(entries, purge_before=None)
    lamp = history.snapshot(later)["rooms"][ROOM]["lamps"]["ceiling"]
    observed_at = later.isoformat(timespec="microseconds")
    assert lamp == {"on": True, "brightness": 40.0, "color": "#ff0000", "observed_at": observed_at}
