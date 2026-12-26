import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import NamedTuple

from circadia.adapters.timeline.events import (
    Boundary,
    Climate,
    Heating,
    Lighting,
    Media,
    Observation,
    Origin,
    stamp,
)
from circadia.adapters.timeline.periods import Ending, Metric


@dataclass(frozen=True, slots=True, kw_only=True)
class LampStatus:
    device: str
    on: bool | None
    brightness: float | None
    mirek: int | None
    origin: Origin
    sequence: int


@dataclass(frozen=True, slots=True, kw_only=True)
class RoomStatus:
    room: str
    occupied: bool | None
    occupied_since: datetime | None
    estimated: bool
    last_motion: datetime | None
    lighting: Lighting | None
    lamps: tuple[LampStatus, ...]
    climate: Climate | None
    heating: Heating | None
    playback: Media | None
    observed_at: datetime


class Status(StrEnum):
    LIVE = "live"
    STALE = "stale"
    STOPPED = "stopped"
    OFFLINE = "offline"


@dataclass(frozen=True, slots=True, kw_only=True)
class Head:
    status: Status
    updated_at: datetime | None
    cursor: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Snapshot(Head):
    rooms: tuple[RoomStatus, ...]


def snapshot(db: sqlite3.Connection, now: datetime, room: str | None) -> Snapshot:
    rows = db.execute(
        "SELECT body FROM latest JOIN events USING (sequence) "
        "WHERE events.room IS NOT NULL AND (? IS NULL OR events.room=?) "
        "ORDER BY occurred_at, sequence",
        (room, room),
    )
    grouped: dict[str, list[Observation]] = {}
    for row in rows:
        event = Observation.model_validate_json(row["body"])
        if event.room is not None:
            grouped.setdefault(event.room, []).append(event)
    info = head(db, now)
    through = observation_limit(db, now)
    rooms = tuple(
        _status(db, name, grouped[name], now=through) for name in sorted(grouped)
    )
    return Snapshot(
        cursor=info.cursor,
        rooms=rooms,
        status=info.status,
        updated_at=info.updated_at,
    )


def head(db: sqlite3.Connection, now: datetime) -> Head:
    cursor = db.execute("SELECT sequence FROM checkpoint").fetchone()[0]
    updated = _last_update(db)
    return Head(status=_status_at(db, now, updated), updated_at=updated, cursor=cursor)


def observation_limit(db: sqlite3.Connection, now: datetime) -> datetime:
    updated = _last_update(db)
    if updated is None:
        return now
    status = _status_at(db, now, updated)
    if status == Status.STALE:
        return updated
    if status == Status.OFFLINE:
        return max(now, updated)
    return now


def _last_update(db: sqlite3.Connection) -> datetime | None:
    row = db.execute("SELECT recorded_at FROM heartbeat").fetchone()
    return datetime.fromisoformat(row[0]) if row else None


def _status_at(
    db: sqlite3.Connection, now: datetime, updated: datetime | None
) -> Status:
    row = db.execute("SELECT state FROM recorder").fetchone()
    if row is None:
        return Status.OFFLINE
    if row[0] == Boundary.STOP:
        return Status.STOPPED
    if updated is None or now - updated > timedelta(minutes=2):
        return Status.STALE
    return Status.LIVE


def _status(
    db: sqlite3.Connection, room: str, observations: list[Observation], *, now: datetime
) -> RoomStatus:
    lighting = None
    climate = None
    heating = None
    playback = None
    for event in observations:
        match event.payload:
            case Lighting() as scene:
                lighting = scene
            case Climate() as air:
                climate = air
            case Heating() as target:
                heating = target
            case Media() as music:
                playback = music
    occupied, since, estimated = _visit(db, room, now)
    last_motion = db.execute(
        "SELECT max(movement) FROM detectors WHERE room=?", (room,)
    ).fetchone()[0]
    return RoomStatus(
        room=room,
        occupied=occupied,
        occupied_since=since,
        estimated=estimated,
        last_motion=datetime.fromisoformat(last_motion) if last_motion else None,
        lighting=lighting,
        lamps=_lamps(db, room),
        climate=climate,
        heating=heating,
        playback=playback,
        observed_at=observations[-1].occurred_at,
    )


class _Visit(NamedTuple):
    occupied: bool | None
    since: datetime | None
    estimated: bool


def _visit(db: sqlite3.Connection, room: str, now: datetime) -> _Visit:
    row = db.execute(
        "SELECT started, ended, expires, estimated, ending FROM periods "
        "WHERE metric=? AND room=? ORDER BY started DESC, start_seq DESC LIMIT 1",
        (Metric.VISIT, room),
    ).fetchone()
    if row is None or row["ended"] is not None:
        count, known = db.execute(
            "SELECT count(*), count(active) FROM detectors WHERE room=?",
            (room,),
        ).fetchone()
        estimated = row is not None and row["ending"] == Ending.EXPIRED
        occupied = False if count and known == count else None
        return _Visit(occupied, None, estimated=estimated)
    if row["expires"] and row["expires"] <= stamp(now):
        return _Visit(occupied=False, since=None, estimated=True)
    return _Visit(
        occupied=True,
        since=datetime.fromisoformat(row["started"]),
        estimated=bool(row["estimated"]),
    )


def _lamps(db: sqlite3.Connection, room: str) -> tuple[LampStatus, ...]:
    rows = db.execute("SELECT * FROM lamps WHERE room=? ORDER BY device", (room,))
    return tuple(
        LampStatus(
            device=row["device"],
            on=bool(row["power"]) if row["power"] is not None else None,
            brightness=row["brightness"],
            mirek=row["mirek"],
            origin=Origin(row["origin"]),
            sequence=row["sequence"],
        )
        for row in rows
    )
