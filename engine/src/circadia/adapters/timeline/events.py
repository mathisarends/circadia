from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class Kind(StrEnum):
    RECORDING = "recording"
    ACTIVITY = "sensor.activity"
    AVAILABILITY = "sensor.availability"
    LIGHT = "light.changed"
    LIGHTING = "lighting.changed"
    CLIMATE = "climate.measured"
    HEATING = "heating.target"
    THERMOSTAT = "thermostat.reported"
    INTENT = "intent.received"
    PERSON = "person.presence"
    SPEAKER = "speaker.recognized"
    MEDIA = "media.playback"


PERSONAL_KINDS = (Kind.PERSON, Kind.SPEAKER)


class Boundary(StrEnum):
    START = "started"
    STOP = "stopped"
    GAP = "gap"
    CONFIG = "reconfigured"


class Origin(StrEnum):
    AUTOMATIC = "automatic"
    REQUESTED = "requested"
    MANUAL = "manual"
    UNKNOWN = "unknown"


class PlayState(StrEnum):
    PLAYING = "playing"
    PAUSED = "paused"
    STOPPED = "stopped"
    UNKNOWN = "unknown"


class MediaSource(StrEnum):
    SPOTIFY = "spotify"
    RADIO = "radio"
    TV = "tv"
    LINE_IN = "line_in"
    LIBRARY = "library"
    STREAM = "stream"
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


class Lighting(_Record):
    kind: Literal[Kind.LIGHTING] = Kind.LIGHTING
    on: bool | None
    scene: str | None
    mode: str | None
    manual: bool
    simulated: bool


class Climate(_Record):
    kind: Literal[Kind.CLIMATE] = Kind.CLIMATE
    temperature: float | None
    humidity: float | None


class Heating(_Record):
    kind: Literal[Kind.HEATING] = Kind.HEATING
    temperature: float
    reason: str


class Thermostat(_Record):
    kind: Literal[Kind.THERMOSTAT] = Kind.THERMOSTAT
    measured: float | None
    setpoint: float | None
    switched_off: bool | None


class Intent(_Record):
    kind: Literal[Kind.INTENT] = Kind.INTENT
    action: str


class PersonPresence(_Record):
    kind: Literal[Kind.PERSON] = Kind.PERSON
    person: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    home: bool | None
    infer_room: bool = False


class Recognition(_Record):
    kind: Literal[Kind.SPEAKER] = Kind.SPEAKER
    person: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    confidence: float = Field(ge=0, le=1, strict=True)


class Media(_Record):
    kind: Literal[Kind.MEDIA] = Kind.MEDIA
    state: PlayState
    source: MediaSource = MediaSource.UNKNOWN
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    queue_position: int | None = Field(default=None, ge=0)
    volume: int | None = Field(default=None, ge=0, le=100)
    coordinator: str | None = None
    members: tuple[str, ...] = ()


type Payload = Annotated[
    Recording
    | Activity
    | Availability
    | Light
    | Lighting
    | Climate
    | Heating
    | Thermostat
    | Intent
    | PersonPresence
    | Recognition
    | Media,
    Field(discriminator="kind"),
]


class Observation(_Record):
    version: Literal[1] = 1
    id: UUID = Field(default_factory=uuid4)
    occurred_at: AwareDatetime
    source: str = Field(min_length=1, max_length=80)
    room: str | None = Field(default=None, min_length=1)
    device: str | None = Field(default=None, min_length=1)
    correlation_id: str | None = Field(default=None, min_length=1, max_length=128)
    payload: Payload

    @field_validator("occurred_at")
    @classmethod
    def in_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def check_address(self) -> Self:
        if isinstance(self.payload, PersonPresence):
            if self.room is not None or self.device is not None:
                raise ValueError("A phone observation only identifies a person")
            return self
        if not isinstance(self.payload, Recording) and self.room is None:
            raise ValueError("This observation needs a room")
        if (
            isinstance(self.payload, (Activity, Light, Thermostat, Media))
            and self.device is None
        ):
            raise ValueError("This observation needs a device")
        return self


def stamp(value: datetime) -> str:
    if value.utcoffset() is None:
        raise ValueError("Timeline timestamps must include an offset")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


class Entry(_Record):
    sequence: int
    recorded_at: AwareDatetime
    event: Observation
