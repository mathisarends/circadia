import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import override
from zoneinfo import ZoneInfo

from circadia.adapters.offline import SilentJournal, VirtualClock
from circadia.adapters.timeline import (
    Activity,
    Boundary,
    EventStore,
    Recording,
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
