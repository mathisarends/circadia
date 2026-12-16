"""Keep the floor plan in a YAML file next to the configuration."""

import asyncio
import os
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from circadia_server.floorplan import (
    Fixture,
    Floorplan,
    FloorplanRoom,
    PlacedDevice,
    PlacedLamp,
    PlacedSensor,
    Point,
)

_HEADER = "# The floor plan of the home. Circadia rewrites this file when someone arranges it.\n"

type _Number = Annotated[float, Field(allow_inf_nan=False)]
type _Position = tuple[_Number, _Number, _Number]


class FloorplanFile:
    """Read and write the plan as a whole. A write replaces the file in one step."""

    def __init__(self, path: Path) -> None:
        self._path = path

    async def load(self) -> Floorplan:
        return await asyncio.to_thread(self._read)

    async def save(self, plan: Floorplan) -> None:
        await asyncio.to_thread(self._write, plan)

    def _read(self) -> Floorplan:
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return Floorplan()
        try:
            content = _Plan.model_validate(yaml.safe_load(text) or {})
        except (yaml.YAMLError, ValidationError) as exc:
            raise ValueError(f"{self._path} holds no floor plan: {exc}") from None
        return Floorplan(tuple(_room(key, room) for key, room in content.rooms.items()))

    def _write(self, plan: Floorplan) -> None:
        content = {"rooms": {room.id: _entry(room) for room in plan.rooms}}
        text = yaml.safe_dump(content, sort_keys=False, allow_unicode=True, default_flow_style=None)
        # A crash while writing leaves the previous plan in place.
        draft = self._path.with_name(f".{self._path.name}.tmp")
        draft.write_text(_HEADER + text, encoding="utf-8", newline="")
        os.replace(draft, self._path)


class _Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Lamp(_Entry):
    at: _Position
    facing: _Number = 0.0
    fixture: Fixture = Fixture.CEILING


class _Sensor(_Entry):
    at: _Position
    facing: _Number = 0.0


class _Room(_Entry):
    name: str
    corridor: bool = False
    extra: bool = False
    outline: tuple[tuple[_Number, _Number], ...]
    lamps: dict[str, _Lamp] = Field(default_factory=dict)
    sensors: dict[str, _Sensor] = Field(default_factory=dict)


class _Plan(_Entry):
    rooms: dict[str, _Room] = Field(default_factory=dict)


def _room(key: str, room: _Room) -> FloorplanRoom:
    devices: list[PlacedDevice] = [
        PlacedLamp(name, *lamp.at, facing=lamp.facing, fixture=lamp.fixture)
        for name, lamp in room.lamps.items()
    ]
    devices.extend(
        PlacedSensor(name, *sensor.at, facing=sensor.facing)
        for name, sensor in room.sensors.items()
    )
    return FloorplanRoom(
        id=key,
        name=room.name,
        outline=tuple(Point(x, y) for x, y in room.outline),
        devices=tuple(devices),
        corridor=room.corridor,
        extra=room.extra,
    )


def _entry(room: FloorplanRoom) -> dict[str, object]:
    entry: dict[str, object] = {"name": room.name}
    if room.corridor:
        entry["corridor"] = True
    if room.extra:
        entry["extra"] = True
    entry["outline"] = [[point.x, point.y] for point in room.outline]
    lamps = {
        device.id: {
            "at": [device.x, device.y, device.z],
            "facing": device.facing,
            "fixture": str(device.fixture),
        }
        for device in room.devices
        if isinstance(device, PlacedLamp)
    }
    sensors = {
        device.id: {"at": [device.x, device.y, device.z], "facing": device.facing}
        for device in room.devices
        if isinstance(device, PlacedSensor)
    }
    if lamps:
        entry["lamps"] = lamps
    if sensors:
        entry["sensors"] = sensors
    return entry
