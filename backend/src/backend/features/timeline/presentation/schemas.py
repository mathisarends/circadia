from datetime import datetime
from enum import StrEnum
from typing import Self
from uuid import uuid4

from pydantic import AwareDatetime, ConfigDict, Field, model_validator

from backend.presentation import Schema
from circadia.adapters.timeline import (
    Audience,
    Climate,
    Doubt,
    Ending,
    Entry,
    EventFilter,
    Evidence,
    Heating,
    Kind,
    Lighting,
    Metric,
    Origin,
    PeriodFilter,
    Place,
    Status,
    StayFilter,
)


class _Window(Schema):
    room: str | None = None
    since: AwareDatetime | None = None
    until: AwareDatetime | None = None
    limit: int = Field(default=100, ge=1, le=500)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if (
            self.since is not None
            and self.until is not None
            and self.since >= self.until
        ):
            raise ValueError("The end of the window must follow its start")
        return self


class EventQuery(_Window):
    device: str | None = None
    kind: Kind | None = None
    after: int = Field(default=0, ge=0, lt=2**63)

    def filters(self) -> EventFilter:
        return EventFilter(
            room=self.room,
            device=self.device,
            kind=self.kind,
            since=self.since,
            until=self.until,
        )


class PeriodQuery(_Window):
    device: str | None = None
    metric: Metric | None = None
    offset: int = Field(default=0, ge=0, lt=2**63)

    def filters(self) -> PeriodFilter:
        return PeriodFilter(
            room=self.room,
            device=self.device,
            metric=self.metric,
            since=self.since,
            until=self.until,
        )


class PersonalQuery(_Window):
    person: str | None = None
    kind: Kind | None = None
    after: int = Field(default=0, ge=0, lt=2**63)

    def filters(self) -> EventFilter:
        return EventFilter(
            audience=Audience.PEOPLE,
            person=self.person,
            room=self.room,
            kind=self.kind,
            since=self.since,
            until=self.until,
        )


class StayQuery(_Window):
    person: str | None = None
    metric: Place | None = None
    offset: int = Field(default=0, ge=0, lt=2**63)

    def filters(self) -> StayFilter:
        return StayFilter(
            person=self.person,
            room=self.room,
            metric=self.metric,
            since=self.since,
            until=self.until,
        )


class Action(StrEnum):
    SCENE = "scene"
    OFF = "off"
    MODE = "mode"
    PAUSE = "set_override"
    RESUME = "clear_override"
    CONTEXT = "context"


class IntentSchema(Schema):
    action: Action
    scene: str | None = None
    mode: str | None = None
    source: str | None = None
    state: str | None = None
    correlation_id: str | None = Field(default=None, min_length=1, max_length=128)

    def identified(self) -> str:
        if self.correlation_id is None:
            self.correlation_id = str(uuid4())
        return self.correlation_id


class ReceiptSchema(Schema):
    correlation_id: str


class _Record(Schema):
    model_config = ConfigDict(alias_generator=None, extra="ignore")


class Page(_Record):
    events: list[Entry]
    cursor: int
    discarded_through: int
    has_more: bool


class LampStatus(_Record):
    device: str
    on: bool | None
    brightness: float | None
    mirek: int | None
    origin: Origin
    sequence: int


class RoomStatus(_Record):
    room: str
    occupied: bool | None
    occupied_since: datetime | None
    estimated: bool
    last_motion: datetime | None
    lighting: Lighting | None
    lamps: list[LampStatus]
    climate: Climate | None
    heating: Heating | None
    observed_at: datetime


class Snapshot(_Record):
    status: Status
    updated_at: datetime | None
    cursor: int
    rooms: list[RoomStatus]


class Period(_Record):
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


class PersonStatus(_Record):
    person: str
    home: bool | None
    home_changed_at: datetime | None
    room: str | None
    room_since: datetime | None
    evidence: Evidence | None
    confidence: float | None
    doubt: Doubt | None
    observed_at: datetime


class Household(_Record):
    cursor: int
    updated_at: datetime | None
    status: Status
    people: list[PersonStatus]


class Stay(_Record):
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
