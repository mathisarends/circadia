from typing import Annotated

from pydantic import Field

from backend.features.home.domain import LampKind, Point, RoomType, SunEvent, ViewAngle
from backend.presentation import Schema

_MINUTES_PER_DAY = 1440

_Id = Annotated[str, Field(min_length=1)]
_Percent = Annotated[float, Field(ge=0, le=100)]
_Length = Annotated[float, Field(gt=0)]


class PhaseSchema(Schema):
    id: _Id
    name: str
    start: float = Field(ge=0, lt=_MINUTES_PER_DAY, description="Minutes after midnight")
    fade: float = Field(ge=0, le=_MINUTES_PER_DAY, description="Minutes")
    sun: SunEvent | None = None


class LightSchema(Schema):
    brightness: _Percent
    warmth: _Percent


class RoomLightSchema(LightSchema):
    lamps: dict[_Id, LightSchema] = Field(default_factory=dict)


class LampSchema(Schema):
    id: _Id
    name: str
    kind: LampKind
    x: float
    z: float


class SensorSchema(Schema):
    id: _Id
    name: str
    battery: _Percent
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
    id: _Id
    name: str
    type: RoomType
    view_angle: ViewAngle
    hold_seconds: float = Field(ge=0)
    lamps: list[LampSchema]
    sensors: list[SensorSchema]
    applied: dict[_Id, RoomLightSchema]
    wants_door: bool


class HomeSchema(Schema):
    phases: list[PhaseSchema]
    rooms: list[RoomSchema]
    occupied_room_id: _Id
    doors: list[DoorSchema]
    spare: list[LampSchema | SensorSchema]
