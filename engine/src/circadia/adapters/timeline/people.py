import sqlite3
from dataclasses import dataclass
from datetime import timedelta

from circadia.adapters.timeline.events import (
    Activity,
    Availability,
    Boundary,
    Entry,
    Kind,
    PersonPresence,
    Recognition,
    Recording,
    stamp,
)
from circadia.adapters.timeline.periods import Ending, Metric
from circadia.adapters.timeline.stays import Doubt, Evidence, Place

_STRONG = 0.8
_ECHO = timedelta(seconds=5)
_VALIDITY = timedelta(minutes=5)


def reset(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS people (
        person TEXT PRIMARY KEY, home INTEGER, changed TEXT, observed TEXT NOT NULL,
        infer INTEGER NOT NULL DEFAULT 0, doubt TEXT, doubt_until TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS stays (
        person TEXT NOT NULL, metric TEXT NOT NULL, room TEXT, evidence TEXT NOT NULL,
        confidence REAL, started TEXT NOT NULL, last_signal TEXT NOT NULL, expires TEXT,
        ended TEXT, ending TEXT, start_seq INTEGER NOT NULL, end_seq INTEGER,
        PRIMARY KEY(person,metric,start_seq)
    )""")
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS located ON stays "
        "(person, metric) WHERE ended IS NULL"
    )
    db.execute("CREATE INDEX IF NOT EXISTS stay_starts ON stays(started)")
    db.execute("DELETE FROM people")
    db.execute("DELETE FROM stays")


def interrupt(db: sqlite3.Connection, entry: Entry, at: str) -> None:
    _expire(db, at)
    db.execute(
        "UPDATE stays SET ended=?, ending=?, end_seq=? WHERE ended IS NULL",
        (at, Ending.INTERRUPTED, entry.sequence),
    )
    signal = entry.event.payload
    if isinstance(signal, Recording) and signal.state == Boundary.GAP:
        db.execute("DELETE FROM people WHERE infer=0")
        db.execute(
            "UPDATE people SET home=NULL,changed=NULL,doubt=NULL,doubt_until=NULL"
        )
    else:
        db.execute("DELETE FROM people")


def apply(db: sqlite3.Connection, entry: Entry) -> None:
    event = entry.event
    signal = event.payload
    if not isinstance(signal, (Activity, Availability, PersonPresence, Recognition)):
        return
    step = _Step(db, entry, stamp(event.occurred_at))
    _expire(db, step.at)
    if isinstance(signal, (PersonPresence, Recognition)):
        db.execute(
            "INSERT INTO people(person, observed) VALUES (?,?) "
            "ON CONFLICT(person) DO UPDATE SET observed=excluded.observed",
            (signal.person, step.at),
        )
    match signal:
        case PersonPresence():
            step.phone(signal)
        case Recognition():
            step.voice(signal)
        case Activity(active=True):
            step.detect()
        case Availability(online=False):
            step.vacant(Ending.INTERRUPTED)
        case Activity(detector="presence"):
            step.vacant(Ending.CLEARED)


def _expire(db: sqlite3.Connection, at: str) -> None:
    db.execute(
        "UPDATE stays SET ended=expires, ending=? WHERE ended IS NULL AND expires<=?",
        (Ending.EXPIRED, at),
    )


@dataclass(frozen=True, slots=True)
class _Step:
    db: sqlite3.Connection
    entry: Entry
    at: str

    def phone(self, signal: PersonPresence) -> None:
        person = signal.person
        self.db.execute(
            "UPDATE people SET changed=CASE WHEN home IS NOT ? THEN ? ELSE changed END,"
            "home=?, infer=? WHERE person=?",
            (signal.home, self.at, signal.home, signal.infer_room, person),
        )
        if signal.home:
            self._open(person, Evidence.PHONE)
        else:
            reason = Ending.CLEARED if signal.home is False else Ending.INTERRUPTED
            self._end(person, Place.HOME, reason)
            if signal.home is False:
                self._end(person, Place.ROOM, Ending.CLEARED)
        if not self._single():
            self._end_guesses()

    def voice(self, signal: Recognition) -> None:
        self._end_guesses()
        person = signal.person
        if signal.confidence < _STRONG:
            self._doubt(person, Doubt.WEAK)
            return
        home = self.db.execute(
            "SELECT home FROM people WHERE person=?", (person,)
        ).fetchone()[0]
        if home == 0 or self._echo(person):
            self._end(person, Place.ROOM, Ending.INTERRUPTED)
            self._doubt(person, Doubt.CONFLICT)
            return
        self.db.execute(
            "UPDATE people SET doubt=NULL,doubt_until=NULL WHERE person=?", (person,)
        )
        self._end_previous(person, Evidence.VOICE)
        self._open(
            person,
            Evidence.VOICE,
            confidence=signal.confidence,
            expires=stamp(self.entry.event.occurred_at + _VALIDITY),
        )

    def detect(self) -> None:
        person = self._single()
        if person is None:
            return
        active = self.db.execute(
            "SELECT room,expires FROM periods WHERE metric=? AND ended IS NULL",
            (Metric.VISIT,),
        ).fetchall()
        if len(active) != 1 or active[0][0] != self.entry.event.room:
            self._end_guesses()
            return
        if self.db.execute(
            "SELECT 1 FROM stays WHERE evidence=? AND ended IS NULL",
            (Evidence.VOICE,),
        ).fetchone():
            return
        self._end_previous(person, Evidence.INFERRED)
        self._open(person, Evidence.INFERRED, expires=active[0][1])

    def vacant(self, reason: Ending) -> None:
        room = self.entry.event.room
        if self.db.execute(
            "SELECT 1 FROM periods WHERE metric=? AND room=? AND ended IS NULL",
            (Metric.VISIT, room),
        ).fetchone():
            return
        self.db.execute(
            "UPDATE stays SET ended=?,ending=?,end_seq=? "
            "WHERE room=? AND ended IS NULL",
            (self.at, reason, self.entry.sequence, room),
        )

    def _open(
        self,
        person: str,
        evidence: Evidence,
        *,
        expires: str | None = None,
        confidence: float | None = None,
    ) -> None:
        place = Place.HOME if evidence == Evidence.PHONE else Place.ROOM
        self.db.execute(
            "INSERT INTO stays(person,metric,room,evidence,confidence,started,"
            "last_signal,expires,start_seq) VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(person,metric) WHERE ended IS NULL DO UPDATE SET "
            "last_signal=excluded.last_signal,expires=excluded.expires,"
            "confidence=excluded.confidence",
            (
                person,
                place,
                self.entry.event.room,
                evidence,
                confidence,
                self.at,
                self.at,
                expires,
                self.entry.sequence,
            ),
        )

    def _end(self, person: str, place: Place, reason: Ending) -> None:
        self.db.execute(
            "UPDATE stays SET ended=?,ending=?,end_seq=? "
            "WHERE person=? AND metric=? AND ended IS NULL",
            (self.at, reason, self.entry.sequence, person, place),
        )

    def _end_previous(self, person: str, evidence: Evidence) -> None:
        self.db.execute(
            "UPDATE stays SET ended=?,ending=?,end_seq=? "
            "WHERE person=? AND metric=? AND ended IS NULL "
            "AND (room!=? OR evidence!=?)",
            (
                self.at,
                Ending.CHANGED,
                self.entry.sequence,
                person,
                Place.ROOM,
                self.entry.event.room,
                evidence,
            ),
        )

    def _doubt(self, person: str, reason: Doubt) -> None:
        until = stamp(self.entry.event.occurred_at + _VALIDITY)
        self.db.execute(
            "UPDATE people SET doubt=?,doubt_until=? WHERE person=?",
            (reason, until, person),
        )

    def _echo(self, person: str) -> bool:
        event = self.entry.event
        row = self.db.execute(
            """SELECT kind FROM events INDEXED BY occurred
               WHERE occurred_at > ? AND (occurred_at, sequence) < (?, ?)
                 AND (kind = ? OR (
                   kind = ? AND room != ?
                   AND json_extract(body, '$.payload.person') = ?
                   AND json_extract(body, '$.payload.confidence') >= ?
                 ))
               ORDER BY occurred_at DESC, sequence DESC LIMIT 1""",
            (
                stamp(event.occurred_at - _ECHO),
                self.at,
                self.entry.sequence,
                Kind.RECORDING,
                Kind.SPEAKER,
                event.room,
                person,
                _STRONG,
            ),
        ).fetchone()
        return row is not None and row[0] == Kind.SPEAKER

    def _single(self) -> str | None:
        if self.db.execute(
            "SELECT 1 FROM people WHERE doubt_until>?", (self.at,)
        ).fetchone():
            return None
        candidates = self.db.execute(
            "SELECT person,home,infer FROM people WHERE home IS NOT 0"
        ).fetchall()
        if len(candidates) != 1:
            return None
        person, home, infer = candidates[0]
        if not home or not infer:
            return None
        return person

    def _end_guesses(self) -> None:
        self.db.execute(
            "UPDATE stays SET ended=?,ending=?,end_seq=? "
            "WHERE evidence=? AND ended IS NULL",
            (self.at, Ending.INTERRUPTED, self.entry.sequence, Evidence.INFERRED),
        )
