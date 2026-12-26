from collections.abc import Mapping
from copy import deepcopy
from typing import Any, TypedDict

from pydantic import Field, JsonValue, ValidationError

from circadia.config.home import SensorSettings
from circadia.config.problems import ConfigError, Place, Problem, Source
from circadia.config.types import Label, Model, Name

DEFAULT_SCENES: dict[str, JsonValue] = {
    "bright": {"brightness": 85, "warmth": 28},
    "cosy": {"brightness": 40, "warmth": 63},
    "dim": {"brightness": 5, "warmth": 87},
}


class PinnedSensor(SensorSettings):
    alias: Name


class HueEquipment(Model):
    lamps: Mapping[Name, dict[str, JsonValue]] = Field(default_factory=dict)
    hue_scenes: Mapping[Name, Label] = Field(default_factory=dict)


class Hardware(Model):
    rooms: Mapping[Label, HueEquipment]
    sensors: Mapping[Label, PinnedSensor]


class _HardwareSection(TypedDict):
    rooms: dict[str, dict[str, JsonValue]]
    sensors: dict[str, dict[str, JsonValue]]


class _CompactHome(TypedDict):
    rooms: dict[str, dict[str, JsonValue]]
    hardware: _HardwareSection


def expanded(source: Source) -> dict[str, JsonValue]:
    data = deepcopy(dict(source.data))
    if "hardware" not in data:
        return data
    try:
        hardware = Hardware.model_validate(data.pop("hardware"))
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            path = ("hardware", *error["loc"])
            problems.append(Problem(source.file, source.line(path), path, error["msg"]))
        raise ConfigError(problems) from exc
    rooms = data.get("rooms")
    if isinstance(rooms, dict):
        for key, room in rooms.items():
            if isinstance(room, dict):
                _expand_room(source, hardware, key, room=room)
    return data


def compact_rooms(rooms: Mapping[str, dict[str, Any]]) -> _CompactHome:
    short = {}
    sensors = {}
    lights = {}
    for key, original in rooms.items():
        room = dict(original)
        if _heating_only(room):
            short[key] = room
            continue
        hue = room.get("hue_room")
        if not isinstance(hue, str):
            raise ValueError(f"{key} needs a Hue room for lighting equipment.")
        if hue in lights:
            raise ValueError(f"Several rooms use {hue}.")
        lights[hue] = {
            field: room.pop(field) for field in ("lamps", "hue_scenes") if field in room
        }
        if room.get("name") == hue:
            del room["name"]
        names = []
        for alias, entry in room.get("sensors", {}).items():
            details = dict(entry)
            label = details.pop("zigbee")
            if label in sensors:
                raise ValueError(f"Several entries use {label}.")
            names.append(label)
            sensors[label] = {"alias": alias, **details}
        room["sensors"] = names
        short[key] = room
    return {"rooms": short, "hardware": {"rooms": lights, "sensors": sensors}}


def _expand_room(
    source: Source, hardware: Hardware, key: str, *, room: dict[str, Any]
) -> None:
    def fail(place: Place, message: str) -> ConfigError:
        path = ("rooms", key, *place)
        return ConfigError([Problem(source.file, source.line(path), path, message)])

    if _heating_only(room):
        return
    hue = room.get("hue_room")
    if not isinstance(hue, str) or hue not in hardware.rooms:
        raise fail(
            ("hue_room",),
            "Choose a room from hardware.rooms. Use sync for new Hue rooms.",
        )
    if "lamps" in room or "hue_scenes" in room:
        raise fail((), "The hardware block already supplies lamps and hue_scenes.")
    room.setdefault("name", hue)
    room.update(hardware.rooms[hue].model_dump(exclude_unset=True))
    names = room.get("sensors", [])
    if not isinstance(names, list):
        raise fail(("sensors",), "List the Zigbee2MQTT names in sensors.")
    sensors = {}
    for index, name in enumerate(names):
        if not isinstance(name, str) or name not in hardware.sensors:
            raise fail(
                ("sensors", index), f"Unknown sensor {name}. Use circadia assign."
            )
        sensor = hardware.sensors[name]
        if sensor.alias in sensors:
            raise fail(
                ("sensors", index), f"Duplicate sensor alias {sensor.alias} in {key}."
            )
        details = sensor.model_dump(exclude={"alias"}, exclude_unset=True)
        sensors[sensor.alias] = {"zigbee": name, **details}
    room["sensors"] = sensors


def _heating_only(room: Mapping[str, Any]) -> bool:
    heated = "heating" in room or "thermostats" in room
    return heated and not {"hue_room", "lamps", "hue_scenes", "sensors"}.intersection(
        room
    )
