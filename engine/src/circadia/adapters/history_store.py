"""The local event log. Every operation runs on the caller's worker thread."""

import json
import sqlite3
import time
from collections.abc import Generator, Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any, TypedDict

_VERSION = 1
_APPLICATION = 0x43495243  # CIRC
_SCHEMA = """
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    room TEXT NOT NULL,
    kind TEXT NOT NULL,
    correlation_id TEXT,
    payload TEXT NOT NULL
);
CREATE INDEX timeline ON events(at);
CREATE INDEX room_timeline ON events(room, at);
CREATE INDEX causes ON events(correlation_id) WHERE correlation_id IS NOT NULL;
CREATE TABLE forgotten (scope TEXT PRIMARY KEY, through_ns INTEGER NOT NULL);
CREATE TABLE replay_context (
    room TEXT NOT NULL, kind TEXT NOT NULL, device TEXT NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY (room, kind, device)
);
PRAGMA application_id=0x43495243;
PRAGMA user_version=1;
"""


@dataclass(frozen=True)
class Entry:
    at: datetime
    room: str
    kind: str
    payload: str
    correlation_id: str | None = None
    received_ns: int = field(default_factory=time.time_ns)


class RecordedEvent(TypedDict):
    id: int
    at: str
    room: str
    kind: str
    correlation_id: str | None
    payload: dict[str, Any]


class EventNotFound(ValueError):
    """The event is outside the retained history."""


class EventStore:
    """One writer, independent readers. The live feed never supplies database IDs."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def append(self, entries: Iterable[Entry], *, purge_before: datetime | None) -> None:
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._open(create=True) as db:
            db.execute("BEGIN IMMEDIATE")
            # A separate CLI can erase a room while its last batch is still in memory.
            barriers = dict(db.execute("SELECT scope, through_ns FROM forgotten"))
            rows = (
                (_stamp(e.at), e.room, e.kind, e.correlation_id, e.payload)
                for e in entries
                if not barriers
                or e.received_ns > max(barriers.get("", 0), barriers.get(_scope(e.room), 0))
            )
            db.executemany(
                "INSERT INTO events(at, room, kind, correlation_id, payload) VALUES(?,?,?,?,?)",
                rows,
            )
            if purge_before is not None:
                _expire(db, _stamp(purge_before))

    def forget(self, room: str | None) -> int:
        with self._open() as db:
            db.execute("BEGIN IMMEDIATE")
            if room is None:
                count = db.execute("DELETE FROM events").rowcount
                db.execute("DELETE FROM replay_context")
                db.execute("DELETE FROM forgotten")
            else:
                count = db.execute("DELETE FROM events WHERE room=?", (room,)).rowcount
                db.execute("DELETE FROM replay_context WHERE room=?", (room,))
            db.execute(
                "INSERT OR REPLACE INTO forgotten VALUES(?, ?)", (_scope(room), time.time_ns())
            )
            return count

    def replay_context(self, room: str | None) -> Iterator[tuple[str, str, dict[str, Any]]]:
        """Decoder setup at the retention boundary, without any earlier readings."""
        with self._open(readonly=True) as db:
            for row in db.execute(
                "SELECT room, kind, payload FROM replay_context WHERE ? IS NULL OR room IN ('', ?)",
                (room, room),
            ):
                yield row["room"], row["kind"], json.loads(row["payload"])

    def related(self, event_id: int) -> list[RecordedEvent]:
        with self._open(readonly=True) as db:
            row = db.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
            if row is None:
                raise EventNotFound(f"No recorded event {event_id}")
            if row["correlation_id"] is None:
                return [_decode(row)]
            return [
                _decode(r)
                for r in db.execute(
                    "SELECT * FROM events WHERE correlation_id=? AND room=? ORDER BY id",
                    (row["correlation_id"], row["room"]),
                )
            ]

    def read(
        self,
        start: datetime | None,
        end: datetime | None,
        room: str | None,
        *,
        kinds: tuple[str, ...] = (),
        after_id: int | None = None,
    ) -> Iterator[RecordedEvent]:
        clauses = []
        params = []
        if after_id is not None:
            clauses.append("(at, id) > (SELECT at, id FROM events WHERE id=?)")
            params.append(after_id)
        if start is not None:
            clauses.append("at >= ?")
            params.append(_stamp(start))
        if end is not None:
            clauses.append("at < ?")
            params.append(_stamp(end))
        if room is not None:
            # Only projections asking for bridge state or gaps need shared events.
            include_global = "bridge" in kinds or "gap" in kinds
            clauses.append("room IN (?, '')" if include_global else "room = ?")
            params.append(room)
        if kinds:
            clauses.append("kind IN (" + ",".join("?" for _ in kinds) + ")")
            params.extend(kinds)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self._open(readonly=True) as db:
            for row in db.execute("SELECT * FROM events" + where + " ORDER BY at, id", params):
                yield _decode(row)

    @contextmanager
    def _open(
        self, *, create: bool = False, readonly: bool = False
    ) -> Generator[sqlite3.Connection]:
        mode = "rwc" if create else "rw"
        if readonly:
            mode = "ro"
        uri = f"{self._path.resolve().as_uri()}?mode={mode}"
        try:
            with closing(sqlite3.connect(uri, uri=True)) as db:
                db.row_factory = sqlite3.Row
                version = db.execute("PRAGMA user_version").fetchone()[0]
                application = db.execute("PRAGMA application_id").fetchone()[0]
                if create and version == 0 and application == 0:
                    if db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                        raise ValueError("Not a Circadia history database")
                    db.execute("PRAGMA journal_mode=WAL")
                    db.executescript("BEGIN IMMEDIATE;" + _SCHEMA + "COMMIT;")
                elif version != _VERSION:
                    raise ValueError(f"Unsupported history version {version}")
                elif application != _APPLICATION:
                    raise ValueError("Not a Circadia history database")
                if not readonly:
                    db.execute("PRAGMA secure_delete=ON")
                with db:
                    yield db
        except sqlite3.Error as exc:
            raise ValueError(f"Cannot access history at {self._path}: {exc}") from exc


def _expire(db: sqlite3.Connection, cutoff: str) -> None:
    # Bridge discovery may happen just once in a long-running session. Keep the
    # initial decoder setup for the remaining trace, without times or causes.
    db.execute(
        """INSERT OR REPLACE INTO replay_context
           SELECT room, kind, coalesce(json_extract(payload, '$.sensor'),
                 json_extract(payload, '$.light'), ''), payload
           FROM events WHERE at < ? AND kind IN ('devices','bridge','availability','connectivity')
           ORDER BY at, id""",
        (cutoff,),
    )
    db.execute("DELETE FROM events WHERE at < ?", (cutoff,))
    db.execute(
        """DELETE FROM replay_context WHERE NOT EXISTS
           (SELECT 1 FROM events WHERE events.room = replay_context.room
            OR replay_context.room = '')"""
    )


def _stamp(at: datetime) -> str:
    if at.tzinfo is None:
        raise ValueError("History timestamps need a UTC offset")
    return at.astimezone(UTC).isoformat(timespec="microseconds")


def _scope(room: str | None) -> str:
    return sha256(room.encode()).hexdigest() if room else ""


def _decode(row: sqlite3.Row) -> RecordedEvent:
    return RecordedEvent(
        id=row["id"],
        at=row["at"],
        room=row["room"],
        kind=row["kind"],
        correlation_id=row["correlation_id"],
        payload=json.loads(row["payload"]),
    )
