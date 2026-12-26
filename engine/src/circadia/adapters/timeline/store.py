import sqlite3
from collections.abc import Generator, Iterable
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from circadia.adapters.timeline import projection
from circadia.adapters.timeline.events import Entry, Observation, Recognition, stamp

_APPLICATION = 0x43495243
_SCHEMA = 1


class EventStore:
    def __init__(self, path: Path, *, keep_days: int = 30) -> None:
        if not 1 <= keep_days <= 3650:
            raise ValueError("Keep between 1 and 3650 days of history")
        self._path = path
        self._retention = timedelta(days=keep_days)

    def append(self, events: Iterable[Observation], *, now: datetime) -> list[Entry]:
        recorded = stamp(now)
        day = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        cutoff = stamp(day - self._retention)
        with self._transaction() as db:
            changed = _expire(db, cutoff)
            entries = []
            for event in events:
                sequence = _insert(db, event, recorded)
                if sequence is not None:
                    entries.append(
                        Entry(sequence=sequence, recorded_at=now, event=event)
                    )
            projection.advance(db, rebuild=changed)
            db.execute("INSERT OR REPLACE INTO heartbeat VALUES(1, ?)", (recorded,))
            return entries

    def rebuild(self) -> None:
        with self._transaction() as db:
            projection.advance(db, rebuild=True)

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._path, timeout=1)) as db:
            application = db.execute("PRAGMA application_id").fetchone()[0]
            if application == _APPLICATION:
                if db.execute("PRAGMA user_version").fetchone()[0] != _SCHEMA:
                    raise ValueError("Unknown timeline database version")
            elif application or db.execute("SELECT 1 FROM sqlite_schema").fetchone():
                raise ValueError("Choose an empty database for the timeline")
            else:
                _initialize(db)
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()


def _initialize(db: sqlite3.Connection) -> None:
    db.execute("PRAGMA journal_mode = WAL")
    db.executescript(f"""
        BEGIN IMMEDIATE;
        CREATE TABLE events (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            id TEXT NOT NULL UNIQUE,
            recorded_at TEXT NOT NULL, occurred_at TEXT NOT NULL,
            kind TEXT NOT NULL, room TEXT, device TEXT,
            body TEXT NOT NULL
        );
        CREATE INDEX occurred ON events (occurred_at, sequence);
        CREATE INDEX recorded ON events (recorded_at);
        CREATE INDEX rooms ON events (room, sequence);
        CREATE INDEX devices ON events (device, sequence);
        CREATE INDEX kinds ON events (kind, sequence);
        {projection.SCHEMA}
        PRAGMA user_version = {_SCHEMA};
        PRAGMA application_id = {_APPLICATION};
        COMMIT;
    """)


def _expire(db: sqlite3.Connection, cutoff: str) -> bool:
    last = db.execute(
        "SELECT max(sequence) FROM events INDEXED BY recorded WHERE recorded_at < ?",
        (cutoff,),
    ).fetchone()[0]
    if last is None:
        return False
    db.execute("DELETE FROM events WHERE recorded_at < ?", (cutoff,))
    db.execute("UPDATE checkpoint SET discarded = max(discarded, ?)", (last,))
    return True


def _insert(db: sqlite3.Connection, event: Observation, recorded: str) -> int | None:
    body = event.model_dump_json()
    identifier = str(event.id)
    previous = db.execute(
        "SELECT body FROM events WHERE id = ?", (identifier,)
    ).fetchone()
    if previous:
        original = Observation.model_validate_json(previous[0])
        if original == event:
            return None
        if (
            event.source == original.source == "speaker"
            and isinstance(original.payload, Recognition)
            and isinstance(event.payload, Recognition)
        ):
            return None
        raise ValueError("Event ID already belongs to a different observation")
    cursor = db.execute(
        "INSERT INTO events(id, recorded_at, occurred_at, kind, room, device, body) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            identifier,
            recorded,
            stamp(event.occurred_at),
            event.payload.kind,
            event.room,
            event.device,
            body,
        ),
    )
    return cursor.lastrowid
