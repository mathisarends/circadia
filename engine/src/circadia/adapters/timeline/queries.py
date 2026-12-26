import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from circadia.adapters.timeline.events import (
    PERSONAL_KINDS,
    Entry,
    Kind,
    Observation,
    stamp,
)
from circadia.adapters.timeline.periods import Period, PeriodFilter, read_periods
from circadia.adapters.timeline.state import Snapshot, observation_limit, snapshot
from circadia.adapters.timeline.stays import (
    Household,
    Stay,
    StayFilter,
    household,
    read_stays,
)


class Audience(StrEnum):
    HOUSE = "house"
    PEOPLE = "people"
    ALL = "all"


@dataclass(frozen=True, slots=True, kw_only=True)
class EventFilter:
    audience: Audience = Audience.HOUSE
    person: str | None = None
    room: str | None = None
    device: str | None = None
    kind: Kind | None = None
    since: datetime | None = None
    until: datetime | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Page:
    events: tuple[Entry, ...]
    cursor: int
    discarded_through: int
    has_more: bool


_ALL_PERIODS = PeriodFilter()
_ALL_STAYS = StayFilter()
_PRIVATE_MARKS = ",".join("?" for _ in PERSONAL_KINDS)


class Timeline:
    def __init__(self, path: Path) -> None:
        self._path = path

    def events(
        self, filters: EventFilter = EventFilter(), *, after: int = 0, limit: int = 100
    ) -> Page:
        if not 0 <= after < 2**63 or not 1 <= limit <= 500:
            raise ValueError("Expected a non-negative cursor and a limit of 1 to 500")
        sql = "SELECT sequence, recorded_at, body FROM events WHERE sequence > ?"
        values: list[str | int] = [after]
        if filters.audience != Audience.ALL:
            operator = "IN" if filters.audience == Audience.PEOPLE else "NOT IN"
            sql += f" AND kind {operator} ({_PRIVATE_MARKS})"
            values.extend(PERSONAL_KINDS)
        if filters.person is not None:
            sql += " AND json_extract(body,'$.payload.person')=?"
            values.append(filters.person)
        for name, value in (
            ("room", filters.room),
            ("device", filters.device),
            ("kind", filters.kind),
        ):
            if value is not None:
                sql += f" AND {name} = ?"
                values.append(value)
        if filters.since is not None:
            sql += " AND occurred_at >= ?"
            values.append(stamp(filters.since))
        if filters.until is not None:
            sql += " AND occurred_at < ?"
            values.append(stamp(filters.until))
        sql += " ORDER BY sequence LIMIT ?"
        values.append(limit + 1)
        with self._snapshot() as db:
            watermark, discarded = db.execute(
                "SELECT sequence, discarded FROM checkpoint"
            ).fetchone()
            rows = db.execute(sql, values).fetchall()
        entries = tuple(_entry(row) for row in rows[:limit])
        more = len(rows) > limit
        return Page(
            events=entries,
            cursor=entries[-1].sequence if more else watermark,
            discarded_through=discarded,
            has_more=more,
        )

    def state(self, now: datetime, *, room: str | None = None) -> Snapshot:
        with self._snapshot() as db:
            return snapshot(db, now, room)

    def periods(
        self,
        now: datetime,
        filters: PeriodFilter = _ALL_PERIODS,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[Period, ...]:
        with self._snapshot() as db:
            through = observation_limit(db, now)
            return read_periods(db, filters, through, limit=limit, offset=offset)

    def people(self, now: datetime) -> Household:
        with self._snapshot() as db:
            return household(db, now)

    def stays(
        self,
        now: datetime,
        filters: StayFilter = _ALL_STAYS,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[Stay, ...]:
        with self._snapshot() as db:
            through = observation_limit(db, now)
            return read_stays(db, filters, through, limit=limit, offset=offset)

    def latest(self) -> tuple[Entry, ...]:
        with self._snapshot() as db:
            rows = db.execute(
                "SELECT sequence, recorded_at, body FROM latest JOIN events USING "
                "(sequence) ORDER BY sequence"
            )
            return tuple(_entry(row) for row in rows)

    @contextmanager
    def _snapshot(self) -> Generator[sqlite3.Connection]:
        uri = self._path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            yield db


def _entry(row: sqlite3.Row) -> Entry:
    sequence, recorded, body = row
    return Entry(
        sequence=sequence,
        recorded_at=datetime.fromisoformat(recorded),
        event=Observation.model_validate_json(body),
    )
