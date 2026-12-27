import sqlite3
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from circadia.adapters.timeline.events import stamp
from circadia.adapters.timeline.periods import Ending
from circadia.adapters.timeline.state import Status, head, observation_limit


class Place(StrEnum):
    HOME = "person.home"
    ROOM = "person.visit"


class Evidence(StrEnum):
    PHONE = "phone"
    VOICE = "voice"
    INFERRED = "inferred"


class Doubt(StrEnum):
    WEAK = "low_confidence"
    CONFLICT = "conflicting_signals"


@dataclass(frozen=True, slots=True, kw_only=True)
class PersonStatus:
    person: str
    home: bool | None
    home_changed_at: datetime | None
    room: str | None
    room_since: datetime | None
    evidence: Evidence | None
    confidence: float | None
    doubt: Doubt | None
    observed_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class Household:
    cursor: int
    updated_at: datetime | None
    status: Status
    people: tuple[PersonStatus, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Stay:
    person: str
    metric: Place
    room: str | None
    evidence: Evidence
    confidence: float | None
    started_at: datetime
    ended_at: datetime | None
    duration_seconds: float
    ending: Ending | None
    start_sequence: int
    end_sequence: int | None


@dataclass(frozen=True, slots=True, kw_only=True)
class StayFilter:
    person: str | None = None
    metric: Place | None = None
    room: str | None = None
    since: datetime | None = None
    until: datetime | None = None


def household(db: sqlite3.Connection, now: datetime) -> Household:
    info = head(db, now)
    at = stamp(observation_limit(db, now))
    rows = db.execute(
        "SELECT p.*, s.room, s.started, s.evidence, s.confidence FROM people p "
        "LEFT JOIN stays s ON s.person=p.person AND s.metric=? AND s.ended IS NULL "
        "AND (s.expires IS NULL OR s.expires>?) ORDER BY p.person",
        (Place.ROOM, at),
    )
    return Household(
        cursor=info.cursor,
        updated_at=info.updated_at,
        status=info.status,
        people=tuple(_status(row, at) for row in rows),
    )


def read_stays(
    db: sqlite3.Connection,
    filters: StayFilter,
    now: datetime,
    *,
    limit: int,
    offset: int,
) -> tuple[Stay, ...]:
    if not 1 <= limit <= 500 or not 0 <= offset < 2**63:
        raise ValueError("Expected a non-negative offset and a limit of 1 to 500")
    if filters.since is not None and stamp(filters.since) > stamp(now):
        return ()
    sql = "SELECT * FROM stays WHERE started<=?"
    values: list[str | int] = [stamp(now)]
    for name, value in (
        ("person", filters.person),
        ("metric", filters.metric),
        ("room", filters.room),
    ):
        if value is not None:
            sql += f" AND {name}=?"
            values.append(value)
    if filters.since is not None:
        sql += " AND coalesce(ended,expires,'9999')>?"
        values.append(stamp(filters.since))
    if filters.until is not None:
        sql += " AND started<?"
        values.append(stamp(filters.until))
    sql += " ORDER BY started DESC, start_seq DESC, person, metric LIMIT ? OFFSET ?"
    values.extend([limit, offset])
    return tuple(_stay(row, now) for row in db.execute(sql, values))


def _status(row: sqlite3.Row, at: str) -> PersonStatus:
    doubt = None
    if row["doubt_until"] and row["doubt_until"] > at:
        doubt = Doubt(row["doubt"])
    return PersonStatus(
        person=row["person"],
        home=bool(row["home"]) if row["home"] is not None else None,
        home_changed_at=_parse(row["changed"]),
        room=row["room"],
        room_since=_parse(row["started"]),
        evidence=Evidence(row["evidence"]) if row["evidence"] else None,
        confidence=row["confidence"],
        doubt=doubt,
        observed_at=datetime.fromisoformat(row["observed"]),
    )


def _stay(row: sqlite3.Row, now: datetime) -> Stay:
    start = datetime.fromisoformat(row["started"])
    end = _parse(row["ended"])
    reason = Ending(row["ending"]) if row["ending"] else None
    if end is None and row["expires"] and row["expires"] <= stamp(now):
        end = datetime.fromisoformat(row["expires"])
        reason = Ending.EXPIRED
    return Stay(
        person=row["person"],
        metric=Place(row["metric"]),
        room=row["room"],
        evidence=Evidence(row["evidence"]),
        confidence=row["confidence"],
        started_at=start,
        ended_at=end,
        duration_seconds=((end or now) - start).total_seconds(),
        ending=reason,
        start_sequence=row["start_seq"],
        end_sequence=row["end_seq"],
    )


def _parse(timestamp: str | None) -> datetime | None:
    return datetime.fromisoformat(timestamp) if timestamp else None
