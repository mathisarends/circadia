import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import override
from zoneinfo import ZoneInfo

from homes import example

from circadia.adapters.offline import SilentJournal, VirtualClock
from circadia.adapters.timeline import (
    Activity,
    Boundary,
    Capture,
    Entry,
    EventStore,
    Place,
    Recording,
    StayFilter,
    Timeline,
    Writer,
)

_START = datetime(2026, 12, 12, 12, tzinfo=UTC)


class FailureReport(SilentJournal):
    def __init__(self) -> None:
        self.unavailable = asyncio.Event()

    @override
    def record(self, kind: str, room: str, **fields: object) -> None:
        if kind == "timeline_unavailable":
            self.unavailable.set()


async def test_storage_recovers_with_an_explicit_gap(tmp_path: Path) -> None:
    path = tmp_path / "missing" / "timeline.db"
    clock = VirtualClock(_START, ZoneInfo("UTC"))
    log = FailureReport()
    capture = Writer(EventStore(path), clock, log)
    async with capture.running():
        capture.emit(
            "sim",
            Activity(detector="motion", active=True),
            room="kitchen",
            device="door",
        )
        await asyncio.wait_for(log.unavailable.wait(), timeout=3)
        await asyncio.to_thread(path.parent.mkdir)
        clock.seconds = 5
        capture.emit(
            "sim", Activity(detector="motion", active=True), room="hall", device="pir"
        )
    timeline = Timeline(path)
    entries = timeline.events().events
    assert entries[0].event.payload == Recording(state=Boundary.GAP, lost=2)
    assert [row.event.room for row in entries] == [None, "hall", None]
    assert entries[-1].event.payload == Recording(state=Boundary.STOP)


async def test_first_incomplete_poll_after_storage_loss_cannot_attribute_a_room(
    tmp_path: Path,
) -> None:
    people = {"alex": {"devices": ["a"]}, "sam": {"devices": ["s"]}}
    presence = {"people": people, "infer_single_occupant": True}
    config = example("circadia", {"presence": presence})
    path = tmp_path / "missing" / "timeline.db"
    clock = VirtualClock(_START, ZoneInfo("UTC"))
    log = FailureReport()
    store = EventStore(path)
    writer = Writer(store, clock, log)
    capture = Capture(config, writer, 60, simulated=True)
    profiles = capture.profiles(clock)
    assert profiles is not None
    committed: asyncio.Queue[list[Entry]] = asyncio.Queue()
    writer.subscribe(committed.put_nowait)
    timeline = Timeline(path)
    visits = StayFilter(metric=Place.ROOM)
    async with asyncio.timeout(5), writer.running():
        profiles.observe({"a": False, "s": True})
        await log.unavailable.wait()
        await asyncio.to_thread(path.parent.mkdir)
        clock.seconds = 30
        profiles.observe({"a": True, "s": True})
        writer.emit(
            "zigbee",
            Activity(detector="presence", active=True),
            room="kitchen",
            device="radar",
        )
        recovered = await committed.get()
        assert recovered[0].event.payload == Recording(state=Boundary.GAP, lost=3)
        assert timeline.stays(clock.local(), visits) == ()
        clock.seconds = 60
        profiles.observe({"a": True, "s": True})
        refreshed = await committed.get()
        assert len(refreshed) == 2
        residents = timeline.people(clock.local()).people
        assert [(p.person, p.home, p.room) for p in residents] == [
            ("alex", True, None),
            ("sam", True, None),
        ]
    store.rebuild()
    assert timeline.stays(clock.local(), visits) == ()


async def test_backpressure_marks_missing_data_without_blocking_shutdown(
    tmp_path: Path,
) -> None:
    path = tmp_path / "home.db"
    clock = VirtualClock(_START, ZoneInfo("UTC"))
    writer = Writer(EventStore(path), clock, SilentJournal())
    async with writer.running():
        for _ in range(1100):
            writer.emit(
                "sim",
                Activity(detector="motion", active=True),
                room="hall",
                device="pir",
            )
    timeline = Timeline(path)
    entries = timeline.events(after=1000).events
    boundary = entries[-2].event.payload
    assert isinstance(boundary, Recording)
    assert boundary.state == Boundary.GAP
    assert boundary.lost + entries[-3].sequence == 1101
