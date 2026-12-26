from enum import StrEnum
from typing import Self
from uuid import uuid4

from pydantic import AwareDatetime, Field, model_validator

from backend.presentation import Schema
from circadia.adapters.timeline import (
    Audience,
    EventFilter,
    Kind,
    Metric,
    PeriodFilter,
    Place,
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
