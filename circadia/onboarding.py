"""Turn a read-only hardware inventory into a reviewable first room plan."""

import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import yaml
from pydantic import BaseModel

from circadia.config import Address, Location, parse_config

_PHASES = {"day": "06:30", "evening": "18:30", "night": "23:00"}
_PRESETS = {
    "day": {"brightness": 85, "kelvin": 4000},
    "evening": {"brightness": 40, "kelvin": 2700},
    "night": {"brightness": 5, "kelvin": 2200},
}


@dataclass(frozen=True)
class Draft:
    yaml: str
    rooms: tuple[str, ...]
    warnings: tuple[str, ...]


def draft(
    inventory: object,
    timezone: str,
    assignments: list[str],
    *,
    choose: Callable[[str, tuple[str, ...], str | None], str | None] | None = None,
    location: Location | None = None,
) -> Draft:
    home = _Inventory.model_validate(inventory)
    rooms = _aliases(home.rooms, "room")
    lights = _aliases(home.lights, "light")
    warnings: list[str] = []
    grouped = _group_sensors(home.devices, rooms, assignments, choose, warnings)
    plan = _Plan(timezone)
    for name, room in rooms.items():
        lamps = {key: lamp for key, lamp in lights.items() if lamp.id in room.lights}
        sensors = grouped[name]
        if not any(sensor.activity for sensor in sensors.values()):
            warnings.append(f"{name} skipped. Assign a motion or presence sensor.")
        elif not lamps or {lamp.id for lamp in lamps.values()} != set(room.lights):
            warnings.append(f"{name} skipped. No complete set of Hue lights.")
        elif any(not lamp.dimmable for lamp in lamps.values()):
            warnings.append(f"{name} skipped. Remove non-dimmable devices from the Hue room.")
        else:
            plan.add_room(name, lamps, sensors, warnings)
            plan.import_scenes(name, room, home.scenes, warnings)
    if not plan.rooms:
        details = " ".join(warnings)
        raise ValueError(f"No usable rooms. {details} Try --interactive or --assign IEEE=ROOM.")
    return plan.render(warnings, location)


class _Sensor(BaseModel):
    name: str
    ieee: Address
    capabilities: tuple[str, ...]

    @property
    def activity(self) -> str | None:
        if "presence" in self.capabilities:
            return "presence"
        if "occupancy" in self.capabilities:
            return "motion"
        return None


class _Room(BaseModel):
    name: str
    id: UUID
    lights: tuple[UUID, ...]


class _Light(BaseModel):
    name: str
    id: UUID
    dimmable: bool = True
    temperature: bool = True

    def settings(self, preset: dict[str, int]) -> dict[str, int]:
        if self.temperature:
            return preset.copy()
        return {"brightness": preset["brightness"]}


class _Scene(BaseModel):
    name: str
    hue_scene_id: UUID
    room: UUID
    lights: tuple[UUID, ...]


class _Inventory(BaseModel):
    rooms: list[_Room]
    lights: list[_Light]
    devices: list[_Sensor]
    scenes: list[_Scene] = []


class _Plan:
    def __init__(self, timezone: str) -> None:
        self._timezone = timezone
        self.rooms: dict[str, Any] = {}
        self._scenes: dict[str, Any] = {}
        self._devices: dict[str, Any] = {}
        self._lights: dict[str, str] = {}

    def add_room(
        self, name: str, lamps: dict[str, _Light], sensors: dict[str, _Sensor], warnings: list[str]
    ) -> None:
        room: dict[str, Any] = {"lights": list(lamps)}
        self.rooms[name] = room
        self._lights.update({key: str(lamp.id) for key, lamp in lamps.items()})
        for alias, sensor in sensors.items():
            if sensor.activity:
                room.setdefault(sensor.activity, []).append(alias)
                self._devices[alias] = {"ieee": sensor.ieee}
        sources = [key for key, sensor in sensors.items() if "illuminance" in sensor.capabilities]
        if sources:
            sources.sort(key=lambda key: sensors[key].activity is not None)
            source = sources[0]
            self._devices[source] = {"ieee": sensors[source].ieee}
            room["daylight"] = {
                "sensor": source,
                "below_lux": 100,
                "max_age": "5m",
                "hysteresis_lux": 10,
            }
            if len(sources) > 1:
                warnings.append(
                    f"{name} uses {source} for daylight. Check alternatives {sources[1:]}."
                )
        else:
            warnings.append(f"{name} has no lux sensor. Entries will ignore daylight.")
        for phase, preset in _PRESETS.items():
            scene = phase
            if all(lamp.temperature for lamp in lamps.values()):
                self._scenes[phase] = preset.copy()
            else:
                scene = _unique(f"{name}_{phase}", self._scenes)
                self._scenes[scene] = {key: lamp.settings(preset) for key, lamp in lamps.items()}
            room.setdefault("scenes", {})[phase] = scene

    def import_scenes(
        self, name: str, room: _Room, scenes: list[_Scene], warnings: list[str]
    ) -> None:
        for scene in sorted(scenes, key=lambda item: item.hue_scene_id):
            if scene.room != room.id:
                continue
            if not scene.lights or not set(scene.lights) <= set(room.lights):
                warnings.append(f"{name} skipped incompatible Hue scene {scene.name!r}.")
                continue
            alias = _unique(f"{name}_{_slug(scene.name, 'scene')}", self._scenes)
            self._scenes[alias] = {"hue_scene_id": str(scene.hue_scene_id)}

    def render(self, warnings: list[str], location: Location | None) -> Draft:
        data: dict[str, Any] = {"timezone": self._timezone}
        phases = _PHASES.copy()
        if location is not None:
            data["location"] = location.model_dump()
            phases["evening"] = "sunset"
        data.update(
            {
                "phases": phases,
                "defaults": {
                    "timeout": "2m",
                    "manual_override": "until_vacant",
                    "transitions": {"enter": "200ms", "leave": "8s", "phase_change": "15m"},
                },
                "rooms": self.rooms,
                "scenes": self._scenes,
                "devices": self._devices,
            }
        )
        source = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=None)
        # Keep long UUIDs on their own lines even for small homes.
        source += yaml.safe_dump({"lights": self._lights}, sort_keys=False)
        parse_config(source)
        return Draft(source, tuple(self.rooms), tuple(warnings))


def _slug(value: str, fallback: str) -> str:
    folded = value.casefold().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    text = unicodedata.normalize("NFKD", folded).encode("ascii", "ignore").decode()
    key = re.sub("[^a-z0-9]+", "_", text).strip("_")
    if not key:
        return fallback
    return key if key[0].isalpha() else f"{fallback}_{key}"


def _unique(key: str, taken: Iterable[str]) -> str:
    candidate = key
    suffix = 1
    while candidate in taken:
        suffix += 1
        candidate = f"{key}_{suffix}"
    return candidate


def _aliases[T: (_Room, _Light)](items: list[T], prefix: str) -> dict[str, T]:
    result: dict[str, T] = {}
    for item in sorted(items, key=lambda entry: (entry.name, entry.id)):
        result[_unique(_slug(item.name, prefix), result)] = item
    return result


def _match(sensor: _Sensor, rooms: dict[str, _Room]) -> str | None:
    head, separator, _ = sensor.name.partition("/")
    key = _slug(head, "")
    matches = []
    for alias, room in rooms.items():
        label = _slug(room.name, "")
        if label and (key == label or (not separator and key.startswith(label + "_"))):
            matches.append(alias)
    return matches[0] if len(matches) == 1 else None


def _group_sensors(
    devices: list[_Sensor],
    rooms: dict[str, _Room],
    assignments: list[str],
    choose: Callable[[str, tuple[str, ...], str | None], str | None] | None,
    warnings: list[str],
) -> dict[str, dict[str, _Sensor]]:
    targets = {}
    for item in assignments:
        ieee, _, target = item.partition("=")
        if target not in rooms or ieee in targets:
            raise ValueError(f"Expected unique IEEE=ROOM. Available rooms: {', '.join(rooms)}")
        targets[ieee] = target
    grouped: dict[str, dict[str, _Sensor]] = {room: {} for room in rooms}
    taken: set[str] = set()
    for sensor in sorted(devices, key=lambda item: (item.name, item.ieee)):
        if not sensor.activity and "illuminance" not in sensor.capabilities:
            continue
        room = targets.pop(sensor.ieee, _match(sensor, rooms))
        role = sensor.activity or "daylight"
        label = f"{sensor.name} ({sensor.ieee}, {role})"
        if choose:
            room = choose(label, tuple(rooms), room)
        if not room:
            warnings.append(f"Unassigned {label}.")
            continue
        alias = _unique(_slug(sensor.name, "sensor"), taken)
        taken.add(alias)
        grouped[room][alias] = sensor
    if targets:
        raise ValueError(f"Unknown or unsupported sensor: {', '.join(targets)}")
    return grouped
