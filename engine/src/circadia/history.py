import sqlite3
from collections.abc import Iterator
from pathlib import Path

from circadia.adapters.timeline import (
    Audience,
    EventFilter,
    EventStore,
    Observation,
    Timeline,
)


def inspect_timeline(
    database: Path, *, after: int, simulate: Path | None, rebuild: bool
) -> Iterator[str]:
    store = EventStore(database)
    try:
        if simulate is not None:
            _simulate(database, store, simulate)
        elif rebuild:
            if not database.is_file():
                raise ValueError("Timeline database not found")
            store.rebuild()
        timeline = Timeline(database)
        full = EventFilter(audience=Audience.ALL)
        while True:
            page = timeline.events(full, after=after, limit=500)
            for entry in page.events:
                yield entry.model_dump_json()
            if not page.has_more:
                break
            after = page.cursor
    except sqlite3.Error as exc:
        raise ValueError(f"Cannot read the home timeline: {exc}") from exc


def _simulate(database: Path, store: EventStore, trace: Path) -> None:
    events: list[Observation] = []
    with trace.open(encoding="utf-8") as lines:
        for index, line in enumerate(lines, start=1):
            if line.strip():
                try:
                    events.append(Observation.model_validate_json(line))
                except ValueError as exc:
                    raise ValueError(f"{trace}:{index}: {exc}") from exc
    if not events:
        raise ValueError("A simulation needs at least one observation")
    database.touch(exist_ok=False)
    now = max(event.occurred_at for event in events)
    store.append(events, now=now)
