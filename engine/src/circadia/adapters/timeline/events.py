from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


class Kind(StrEnum):
    RECORDING = "recording"
    ACTIVITY = "sensor.activity"
    AVAILABILITY = "sensor.availability"
    LIGHT = "light.changed"


class Boundary(StrEnum):
    START = "started"
    STOP = "stopped"
    GAP = "gap"
    CONFIG = "reconfigured"


class Origin(StrEnum):
    AUTOMATIC = "automatic"
    MANUAL = "manual"
    UNKNOWN = "unknown"


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Recording(_Record):
    kind: Literal[Kind.RECORDING] = Kind.RECORDING
    state: Boundary
    lost: int = Field(default=0, ge=0)


class Activity(_Record):
    kind: Literal[Kind.ACTIVITY] = Kind.ACTIVITY
    detector: Literal["motion", "presence"]
    active: bool
    hold_seconds: float = Field(default=60, gt=0, le=86400)


class Availability(_Record):
    kind: Literal[Kind.AVAILABILITY] = Kind.AVAILABILITY
    online: bool


class Light(_Record):
    kind: Literal[Kind.LIGHT] = Kind.LIGHT
    origin: Origin
    snapshot: bool = False
    on: bool | None = None
    brightness: float | None = None
    mirek: int | None = None
    scene: str | None = None
    properties: tuple[str, ...] = ()


type Payload = Annotated[
    Recording | Activity | Availability | Light, Field(discriminator="kind")
]


class Observation(_Record):
    version: Literal[1] = 1
    id: UUID = Field(default_factory=uuid4)
    occurred_at: AwareDatetime
    source: str = Field(min_length=1, max_length=80)
    room: str | None = None
    device: str | None = None
    correlation_id: str | None = Field(default=None, min_length=1, max_length=128)
    payload: Payload

    @field_validator("occurred_at")
    @classmethod
    def in_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class Entry(_Record):
    sequence: int
    recorded_at: AwareDatetime
    event: Observation
