import copy
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from circadia.adapters.timeline import (
    Activity,
    EventFilter,
    EventStore,
    Observation,
    Timeline,
)

_START = datetime(2026, 12, 12, 13, tzinfo=UTC)


def motion(number: int, *, room: str = "kitchen") -> Observation:
    return Observation(
        id=UUID(int=number),
        occurred_at=_START + timedelta(seconds=number),
        room=room,
        device="door",
        source="simulation",
        payload=Activity(detector="motion", active=True),
    )


def test_append_once_and_catch_up_after_restart(tmp_path: Path) -> None:
    path = tmp_path / "home.db"
    store = EventStore(path)
    first, second = motion(1), motion(2, room="office")
    store.append([first, second, first], now=_START)
    store = EventStore(path)
    store.append([second, motion(3)], now=_START)
    timeline = Timeline(path)
    partial = timeline.events(limit=2)
    assert partial.has_more
    assert [r.sequence for r in partial.events] == [1, 2]
    page = timeline.events(after=partial.cursor)
    assert not page.has_more
    assert [r.sequence for r in page.events] == [3]
    assert [r.sequence for r in timeline.latest()] == [2, 3]


def test_filtered_cursor_also_advances_over_excluded_events(tmp_path: Path) -> None:
    path = tmp_path / "home.db"
    store = EventStore(path)
    store.append([motion(1), motion(2), motion(3, room="office")], now=_START)
    timeline = Timeline(path)
    window = EventFilter(
        room="kitchen",
        device="door",
        since=motion(1).occurred_at,
        until=motion(2).occurred_at,
    )
    page = timeline.events(window)
    assert [row.sequence for row in page.events] == [1]
    assert page.cursor == 3


def test_rebuild_uses_event_time_and_preserves_delivery_order(tmp_path: Path) -> None:
    path = tmp_path / "home.db"
    store = EventStore(path)
    store.append([motion(2)], now=_START)
    store.append([motion(1)], now=_START)
    timeline = Timeline(path)
    assert [row.sequence for row in timeline.latest()] == [1]
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM latest")
    store.rebuild()
    assert [row.sequence for row in timeline.latest()] == [1]
    assert [row.sequence for row in timeline.events().events] == [1, 2]


def test_conflicting_redelivery_rolls_back_whole_batch(tmp_path: Path) -> None:
    path = tmp_path / "home.db"
    store = EventStore(path)
    event = motion(1)
    store.append([event], now=_START)
    modified = copy.replace(event, room="hall")
    with pytest.raises(ValueError, match="Event ID"):
        store.append([motion(2), modified], now=_START)
    timeline = Timeline(path)
    assert timeline.events().cursor == 1
    assert [row.sequence for row in timeline.latest()] == [1]


def test_expiry_erases_derived_data_and_never_reuses_cursors(tmp_path: Path) -> None:
    path = tmp_path / "home.db"
    store = EventStore(path, keep_days=2)
    timeline = Timeline(path)
    store.append([motion(1)], now=_START)
    later = _START + timedelta(days=3)
    store.append([], now=later)
    assert not timeline.latest()
    assert timeline.events().discarded_through == 1
    store.append([motion(2)], now=later)
    assert [row.sequence for row in timeline.events().events] == [2]


def test_does_not_adopt_an_existing_database(tmp_path: Path) -> None:
    path = tmp_path / "other.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE secrets (data TEXT)")
    store = EventStore(path)
    with pytest.raises(ValueError, match="empty database"):
        store.append([motion(1)], now=_START)
