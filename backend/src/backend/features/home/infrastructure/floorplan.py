from collections.abc import Mapping
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.features.home.domain import (
    HomeRejectedError,
    LampKind,
    Point,
    RoomType,
    ViewAngle,
)
from circadia.config import Document, read_document


class Size(NamedTuple):
    width: float
    depth: float


class Position(NamedTuple):
    x: float
    y: float
    z: float


class Direction(NamedTuple):
    x: float
    z: float


class _Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LampPlace(_Entry):
    kind: LampKind = LampKind.CEILING
    at: Point


class SensorPlace(_Entry):
    at: Position
    facing: Direction
    at_door: bool = False


class RoomPlan(_Entry):
    name: str | None = None
    type: RoomType = RoomType.WOHNEN
    at: Point
    size: Size
    shape: tuple[Point, ...] | None = None
    view: ViewAngle = ViewAngle(azimuth=0.5, elevation=0.74)
    wants_door: bool = False
    lamps: Mapping[str, LampPlace] = Field(default_factory=dict)
    sensors: Mapping[str, SensorPlace] = Field(default_factory=dict)


class DoorPlan(_Entry):
    at: Point
    horizontal: bool
    width: float


class FloorPlan(_Entry):
    rooms: Mapping[str, RoomPlan] = Field(default_factory=dict)
    doors: Mapping[str, DoorPlan] = Field(default_factory=dict)


def parse_floorplan(file: str, text: str) -> tuple[Document, FloorPlan]:
    document = read_document(file, text)
    try:
        return document, FloorPlan.model_validate(document.data)
    except ValidationError as error:
        raise HomeRejectedError(_explain(document, error)) from error


def edited_floorplan(document: Document, plan: FloorPlan) -> Document:
    target = plan.model_dump(mode="json", exclude_defaults=True)
    for section in ("rooms", "doors"):
        document = _edited(document, section, target.get(section, {}))
    return document


def _edited(
    document: Document, section: str, target: dict[str, dict[str, object]]
) -> Document:
    current = document.data.get(section, {})
    if not isinstance(current, dict):
        return document.with_value((section,), target)
    for name in current.keys() - target.keys():
        document = document.without((section, name))
    for name, entry in target.items():
        written = current.get(name)
        if not isinstance(written, dict):
            document = document.with_value((section, name), entry)
            continue
        for key in written.keys() - entry.keys():
            document = document.without((section, name, key))
        for key, value in entry.items():
            if written.get(key) != value:
                document = document.with_value((section, name, key), value)
    return document


def _explain(document: Document, error: ValidationError) -> str:
    [first, *_] = error.errors(include_url=False)
    place = first["loc"]
    where = ".".join(str(part) for part in place)
    return f"{document.file}:{document.line(place)}  {where}: {first['msg']}"
