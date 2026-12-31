from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from backend.features.home.domain import (
    MINUTES_PER_DAY,
    LampId,
    LampKind,
    Point,
    RoomId,
    RoomType,
    SensorId,
    SunEvent,
    ViewAngle,
)
from backend.presentation import Schema
from circadia.day import DayEvent

_Id = Annotated[str, Field(min_length=1)]
_RoomId = Annotated[RoomId, Field(min_length=1)]
_LampId = Annotated[LampId, Field(min_length=1)]
_SensorId = Annotated[SensorId, Field(min_length=1)]
_Percent = Annotated[float, Field(ge=0, le=100)]
_Length = Annotated[float, Field(gt=0)]


class DayScenarioSchema(Schema):
    day: date | None = None
    events: list[DayEvent] = Field(default_factory=list, max_length=256)


class DayStepSchema(Schema):
    at: str
    phase: str | None
    room: _RoomId
    scheduled_scene: str | None
    scene: str | None
    lighting_reason: str | None
    temperature: float | None
    heating_reason: str | None
    away: bool | None


class PhaseSchema(Schema):
    id: _Id
    name: _Id
    start: float = Field(ge=0, lt=MINUTES_PER_DAY, description="Minutes after midnight")
    fade: float = Field(ge=0, le=MINUTES_PER_DAY, description="Minutes")
    sun: SunEvent | None = None


class LightSchema(Schema):
    brightness: _Percent
    warmth: _Percent


class LampLightSchema(LightSchema):
    color: str | None = Field(default=None, pattern="^#[0-9a-fA-F]{6}$")


class RoomLightSchema(LightSchema):
    lamps: dict[_Id, LampLightSchema] = Field(default_factory=dict)
    hue_base: _Id | None = None
    absolute: bool = False
    dynamic: bool = False
    adaptive: bool = False


class LampSchema(Schema):
    id: _LampId
    name: str
    room_id: _RoomId = Field(description="The room of the lamp in Hue")
    kind: LampKind
    x: float
    z: float


class SensorSchema(Schema):
    id: _SensorId
    name: str
    room_id: _RoomId | None
    x: float
    y: float
    z: float
    nx: float
    nz: float
    at_door: bool = False


class DoorSchema(Schema):
    id: _Id
    x: float
    z: float
    horizontal: bool
    width: _Length


class FloorSchema(Schema):
    x: float
    z: float
    width: _Length
    depth: _Length
    shape: list[Point] | None


class RoomSchema(FloorSchema):
    id: _RoomId
    name: _Id
    type: RoomType
    view_angle: ViewAngle
    hold_seconds: float = Field(gt=0)
    lamps: list[LampSchema]
    sensors: list[SensorSchema]
    applied: dict[_Id, RoomLightSchema]
    wants_door: bool
    hue_scenes: dict[_Id, str] = Field(default_factory=dict)
    can_adapt: bool = False


class WaitingRoomSchema(Schema):
    id: _RoomId
    name: str
    hold_seconds: float
    applied: dict[_Id, RoomLightSchema]
    hue_scenes: dict[_Id, str] = Field(default_factory=dict)
    can_adapt: bool = False


class SunTimesSchema(Schema):
    rise: float
    set: float


class HeatingStepSchema(Schema):
    minute: int = Field(ge=0, lt=MINUTES_PER_DAY)
    home: float
    away: float


class RoomClimateSchema(Schema):
    temperature: float | None
    humidity: _Percent | None
    advice: str


class HomeSchema(Schema):
    climate: dict[_Id, RoomClimateSchema] = Field(
        default_factory=dict,
        description="Live room measurements and airing advice, independent of playback",
    )
    heating: dict[_Id, list[HeatingStepSchema]] = Field(
        default_factory=dict,
        description="Today's scheduled room targets in Celsius at home and while away",
    )
    sun: SunTimesSchema | None = Field(
        description=(
            "Minutes after midnight today, or null when the home has no location"
        )
    )
    phases: list[PhaseSchema]
    rooms: list[RoomSchema]
    doors: list[DoorSchema]
    spare: list[LampSchema | SensorSchema] = Field(
        description="Found, but not placed yet"
    )
    waiting_rooms: list[WaitingRoomSchema] = Field(
        description="Hue rooms without a floor plan"
    )


class HomeChangeSchema(Schema):
    phases: list[PhaseSchema] | None = None
    rooms: dict[_Id, RoomSchema | None] = Field(
        default_factory=dict,
        description="Changed rooms. Null takes a room off the floor plan.",
    )
    doors: list[DoorSchema] | None = None


class LampStateSchema(Schema):
    id: _LampId
    is_on: bool
    light: LightSchema


class SensorStateSchema(Schema):
    id: _SensorId
    is_active: bool
    battery: _Percent


class EventType(StrEnum):
    SNAPSHOT = "snapshot"
    HOME = "home"
    LAMP = "lamp"
    SENSOR = "sensor"


class SnapshotEvent(Schema):
    type: Literal[EventType.SNAPSHOT] = EventType.SNAPSHOT
    minute: float = Field(description="Minutes after midnight at the home")
    home: HomeSchema
    lamps: list[LampStateSchema]
    sensors: list[SensorStateSchema]


class HomeChangedEvent(Schema):
    type: Literal[EventType.HOME] = EventType.HOME
    home: HomeSchema


class LampChangedEvent(Schema):
    type: Literal[EventType.LAMP] = EventType.LAMP
    lamp: LampStateSchema


class SensorChangedEvent(Schema):
    type: Literal[EventType.SENSOR] = EventType.SENSOR
    sensor: SensorStateSchema


type HomeEventSchema = Annotated[
    SnapshotEvent | HomeChangedEvent | LampChangedEvent | SensorChangedEvent,
    Field(discriminator="type"),
]


class PreviewHeldEvent(Schema):
    room_id: _RoomId


class LampSwitchSchema(Schema):
    is_on: bool


class RejectionSchema(Schema):
    reason: str
