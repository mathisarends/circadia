import sqlite3

from circadia.adapters.timeline import people, periods, rooms
from circadia.adapters.timeline.events import (
    PERSONAL_KINDS,
    Entry,
    Observation,
    Recording,
)

_REVISION = 5

SCHEMA = """
        CREATE TABLE IF NOT EXISTS checkpoint (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            revision INTEGER NOT NULL,
            sequence INTEGER NOT NULL,
            discarded INTEGER NOT NULL
        );
        INSERT OR IGNORE INTO checkpoint VALUES (1, 0, 0, 0);
        CREATE TABLE IF NOT EXISTS latest (
            kind TEXT NOT NULL, room TEXT NOT NULL, device TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            PRIMARY KEY (kind, room, device)
        );
    """


def advance(db: sqlite3.Connection, *, rebuild: bool = False) -> None:
    revision, sequence, discarded = db.execute(
        "SELECT revision, sequence, discarded FROM checkpoint"
    ).fetchone()
    if revision > _REVISION:
        raise ValueError("This timeline needs a newer engine")
    if rebuild or revision < _REVISION or _late(db, sequence):
        db.execute("DELETE FROM latest")
        db.execute(
            "CREATE TABLE IF NOT EXISTS heartbeat "
            "(id INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS recorder "
            "(id INTEGER PRIMARY KEY CHECK(id=1), state TEXT NOT NULL)"
        )
        periods.reset(db)
        rooms.reset(db)
        people.reset(db)
        sequence = 0
    rows = db.execute(
        "SELECT sequence, recorded_at, body FROM events NOT INDEXED WHERE sequence > ? "
        "ORDER BY occurred_at, sequence",
        (sequence,),
    )
    for number, at, body in rows:
        entry = Entry(
            sequence=number, recorded_at=at, event=Observation.model_validate_json(body)
        )
        _apply(db, entry)
        sequence = max(sequence, number)
    db.execute(
        "UPDATE checkpoint SET revision = ?, sequence = ?",
        (_REVISION, max(sequence, discarded)),
    )


def _late(db: sqlite3.Connection, sequence: int) -> bool:
    row = db.execute(
        "SELECT 1 FROM events NOT INDEXED WHERE sequence > ? AND occurred_at < "
        "(SELECT max(occurred_at) FROM events WHERE sequence <= ?) LIMIT 1",
        (sequence, sequence),
    ).fetchone()
    return row is not None


def _apply(db: sqlite3.Connection, entry: Entry) -> None:
    event = entry.event
    if isinstance(event.payload, Recording):
        db.execute(
            "INSERT OR REPLACE INTO recorder VALUES(1, ?)", (event.payload.state,)
        )
        stopped = periods.interrupt(db, entry)
        people.interrupt(db, entry, stopped)
        rooms.clear(db)
        db.execute("DELETE FROM latest")
    else:
        periods.advance(db, entry)
        rooms.apply(db, entry)
        people.apply(db, entry)
        if event.payload.kind in PERSONAL_KINDS:
            return
    db.execute(
        "INSERT OR REPLACE INTO latest VALUES (?, ?, ?, ?)",
        (event.payload.kind, event.room or "", event.device or "", entry.sequence),
    )
