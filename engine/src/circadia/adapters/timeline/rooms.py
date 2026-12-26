import sqlite3
from datetime import timedelta

from circadia.adapters.timeline.events import (
    Activity,
    Availability,
    Entry,
    Light,
    Lighting,
    stamp,
)
from circadia.adapters.timeline.periods import Ending, Interval, Metric


def reset(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS detectors (
        room TEXT NOT NULL, device TEXT NOT NULL, active INTEGER, movement TEXT,
        PRIMARY KEY(room,device)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS lamps (
        room TEXT NOT NULL, device TEXT NOT NULL,
        power INTEGER, brightness REAL, mirek INTEGER, origin TEXT NOT NULL,
        sequence INTEGER NOT NULL,
        PRIMARY KEY(room,device)
    )""")
    clear(db)


def clear(db: sqlite3.Connection) -> None:
    db.execute("DELETE FROM detectors")
    db.execute("DELETE FROM lamps")


def apply(db: sqlite3.Connection, entry: Entry) -> None:
    match entry.event.payload:
        case Activity() as activity:
            _sense(db, entry, activity)
        case Availability(online=False):
            _unavailable(db, entry)
        case Light() as light:
            _lamp(db, entry, light)
        case Lighting(manual=manual):
            override = Interval(db, entry, Metric.OVERRIDE)
            if manual:
                override.start()
            else:
                override.end(Ending.CLEARED)


def _sense(db: sqlite3.Connection, entry: Entry, signal: Activity) -> None:
    event = entry.event
    visit = Interval(db, entry, Metric.VISIT)
    if signal.detector == "motion":
        if not signal.active:
            return
        db.execute(
            "INSERT OR REPLACE INTO detectors VALUES (?,?,0,?)",
            (event.room, event.device, stamp(event.occurred_at)),
        )
        if not _detected(db, event.room):
            until = event.occurred_at + timedelta(seconds=signal.hold_seconds)
            visit.start(expires=until, estimated=True)
        return
    db.execute(
        "INSERT OR REPLACE INTO detectors VALUES (?,?,?,NULL)",
        (event.room, event.device, signal.active),
    )
    if signal.active:
        visit.start()
    elif not _detected(db, event.room):
        lost = db.execute(
            "SELECT 1 FROM detectors WHERE room=? AND active IS NULL", (event.room,)
        ).fetchone()
        reason = Ending.INTERRUPTED if lost else Ending.CLEARED
        visit.end(reason)


def _unavailable(db: sqlite3.Connection, entry: Entry) -> None:
    event = entry.event
    if event.device is None:
        db.execute("UPDATE detectors SET active=NULL WHERE room=?", (event.room,))
    else:
        db.execute(
            "UPDATE detectors SET active=NULL WHERE room=? AND device=?",
            (event.room, event.device),
        )
    if not _detected(db, event.room):
        visit = Interval(db, entry, Metric.VISIT)
        visit.end(Ending.INTERRUPTED)


def _detected(db: sqlite3.Connection, room: str | None) -> bool:
    row = db.execute(
        "SELECT 1 FROM detectors WHERE room=? AND active=1", (room,)
    ).fetchone()
    return row is not None


def _lamp(db: sqlite3.Connection, entry: Entry, light: Light) -> None:
    event = entry.event
    period = Interval(db, entry, Metric.LIGHT, device=event.device)
    if light.on is True:
        period.start(estimated=light.snapshot)
    elif light.on is False:
        period.end(Ending.CHANGED)
    db.execute(
        """INSERT INTO lamps VALUES (?,?,?,?,?,?,?)
        ON CONFLICT(room,device) DO UPDATE SET
          power = coalesce(excluded.power, lamps.power),
          brightness = coalesce(excluded.brightness, lamps.brightness),
          mirek = coalesce(excluded.mirek, lamps.mirek),
          origin = excluded.origin, sequence = excluded.sequence""",
        (
            event.room,
            event.device,
            light.on,
            light.brightness,
            light.mirek,
            light.origin,
            entry.sequence,
        ),
    )
