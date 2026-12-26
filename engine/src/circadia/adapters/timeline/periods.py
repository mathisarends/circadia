import sqlite3
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from circadia.adapters.timeline.events import (
    Boundary,
    Entry,
    Media,
    Observation,
    Recording,
    stamp,
)


class Metric(StrEnum):
    VISIT = "room.visit"
    LIGHT = "light.on"
    OVERRIDE = "lighting.override"
    PLAYING = "media.playing"


class Ending(StrEnum):
    CLEARED = "cleared"
    EXPIRED = "expired"
    INTERRUPTED = "interrupted"
    CHANGED = "changed"


@dataclass(frozen=True, slots=True, kw_only=True)
class Period:
    metric: Metric
    room: str | None
    device: str | None
    started_at: datetime
    ended_at: datetime | None
    duration_seconds: float
    estimated: bool
    ending: Ending | None
    start_sequence: int
    end_sequence: int | None
    media: Media | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PeriodFilter:
    metric: Metric | None = None
    room: str | None = None
    device: str | None = None
    since: datetime | None = None
    until: datetime | None = None


def reset(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS periods (
        metric TEXT NOT NULL, room TEXT NOT NULL, device TEXT NOT NULL,
        started TEXT NOT NULL, ended TEXT, expires TEXT,
        estimated INTEGER NOT NULL, ending TEXT,
        start_seq INTEGER NOT NULL, end_seq INTEGER,
        PRIMARY KEY(metric, room, device, start_seq)
    )""")
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS active ON periods "
        "(metric, room, device) WHERE ended IS NULL"
    )
    db.execute("CREATE INDEX IF NOT EXISTS starts ON periods(started)")
    db.execute("DELETE FROM periods")


def advance(db: sqlite3.Connection, entry: Entry) -> None:
    _expire(db, stamp(entry.event.occurred_at))


def interrupt(db: sqlite3.Connection, entry: Entry) -> str:
    at = stamp(entry.event.occurred_at)
    payload = entry.event.payload
    if isinstance(payload, Recording) and payload.state == Boundary.START:
        previous = db.execute(
            "SELECT max(occurred_at) FROM events WHERE occurred_at < ? OR "
            "(occurred_at = ? AND sequence < ?)",
            (at, at, entry.sequence),
        ).fetchone()[0]
        if previous is not None:
            at = previous
    _expire(db, at)
    db.execute(
        "UPDATE periods SET ended=?, ending=?, end_seq=? WHERE ended IS NULL",
        (at, Ending.INTERRUPTED, entry.sequence),
    )
    return at


class Interval:
    def __init__(
        self,
        db: sqlite3.Connection,
        entry: Entry,
        metric: Metric,
        *,
        device: str | None = None,
    ) -> None:
        self._db = db
        self._entry = entry
        self._key = (
            metric,
            entry.event.room or "",
            device if device is not None else "",
        )
        self._at = stamp(entry.event.occurred_at)

    def start(
        self, *, expires: datetime | None = None, estimated: bool = False
    ) -> None:
        until = stamp(expires) if expires is not None else None
        self._db.execute(
            "INSERT INTO periods (metric,room,device,started,expires,"
            "estimated,start_seq) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(metric,room,device) "
            "WHERE ended IS NULL DO UPDATE SET expires=excluded.expires",
            (*self._key, self._at, until, estimated, self._entry.sequence),
        )

    def end(self, reason: Ending) -> None:
        self._db.execute(
            "UPDATE periods SET ended=?, ending=?, end_seq=? "
            "WHERE metric=? AND room=? AND device=? AND ended IS NULL",
            (self._at, reason, self._entry.sequence, *self._key),
        )


def read_periods(
    db: sqlite3.Connection,
    filters: PeriodFilter,
    now: datetime,
    *,
    limit: int,
    offset: int,
) -> tuple[Period, ...]:
    if not 1 <= limit <= 500 or not 0 <= offset < 2**63:
        raise ValueError("Expected a non-negative offset and a limit of 1 to 500")
    if filters.since is not None and stamp(filters.since) > stamp(now):
        return ()
    sql = (
        "SELECT *, CASE WHEN metric=? THEN "
        "(SELECT body FROM events WHERE sequence=start_seq) END AS media "
        "FROM periods WHERE started <= ?"
    )
    values: list[str | int] = [Metric.PLAYING, stamp(now)]
    for name, value in (
        ("metric", filters.metric),
        ("room", filters.room),
        ("device", filters.device),
    ):
        if value is not None:
            sql += f" AND {name} = ?"
            values.append(value)
    if filters.since is not None:
        sql += " AND coalesce(ended,expires,'9999') > ?"
        values.append(stamp(filters.since))
    if filters.until is not None:
        sql += " AND started < ?"
        values.append(stamp(filters.until))
    sql += (
        " ORDER BY started DESC, start_seq DESC, metric, room, device LIMIT ? OFFSET ?"
    )
    values.extend([limit, offset])
    return tuple(_period(row, now) for row in db.execute(sql, values))


def _expire(db: sqlite3.Connection, at: str) -> None:
    db.execute(
        "UPDATE periods SET ended=expires, ending=? WHERE ended IS NULL AND expires<=?",
        (Ending.EXPIRED, at),
    )


def _period(row: sqlite3.Row, now: datetime) -> Period:
    start = datetime.fromisoformat(row["started"])
    end = datetime.fromisoformat(row["ended"]) if row["ended"] else None
    reason = Ending(row["ending"]) if row["ending"] else None
    if end is None and row["expires"] and row["expires"] <= stamp(now):
        end = datetime.fromisoformat(row["expires"])
        reason = Ending.EXPIRED
    return Period(
        metric=Metric(row["metric"]),
        room=row["room"] or None,
        device=row["device"] or None,
        started_at=start,
        ended_at=end,
        duration_seconds=((end or now) - start).total_seconds(),
        estimated=bool(row["estimated"]),
        ending=reason,
        start_sequence=row["start_seq"],
        end_sequence=row["end_seq"],
        media=_recording(row["media"]) if row["media"] else None,
    )


def _recording(body: str) -> Media:
    payload = Observation.model_validate_json(body).payload
    if not isinstance(payload, Media):
        raise ValueError("Missing playback at the start of the session")
    return payload
