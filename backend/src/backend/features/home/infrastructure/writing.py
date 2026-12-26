from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict

from backend.features.home.domain import (
    Home,
    HomeChange,
    HomeRejectedError,
    Light,
    Phase,
    Room,
    RoomId,
    RoomLight,
)
from circadia.config import Config, HueVariant, duration
from circadia.reconcile import SensorInventory

from .reading import SUN_WORDS

type _Place = tuple[str, ...]
type _Changes = dict[_Place, object]


class _Owner(NamedTuple):
    room: str
    alias: str


class _PhaseEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    at: str
    name: str | None = None
    fade: str


class _LightEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    brightness: float
    warmth: float
    lamps: Mapping[str, _LightEntry] | None = None


@dataclass(frozen=True, slots=True)
class HomeWriter:
    config: Config
    before: Home
    found: SensorInventory
    changes: _Changes = field(default_factory=dict)

    def write(self, change: HomeChange) -> _Changes:
        rooms = [room for room in change.rooms.values() if room is not None]
        if change.phases is not None:
            self._write_phases(change.phases, rooms)
        for room in rooms:
            if room.id in self.config.home.rooms:
                self._write_room(room, change.phases or self.before.phases)
        self._write_sensors(rooms)
        return self.changes

    def _write_phases(self, phases: tuple[Phase, ...], rooms: Iterable[Room]) -> None:
        before = {phase.id: phase for phase in self.before.phases}
        kept = {phase.id for phase in phases}
        for phase in phases:
            if phase != before.get(phase.id):
                self.changes["phases", phase.id] = _phase_entry(phase).model_dump(
                    exclude_none=True
                )
        for removed in before.keys() - kept:
            self._forget_phase(removed)
        sent = {room.id for room in rooms}
        for index, phase in enumerate(phases):
            if phase.id not in before:
                known = next(
                    (
                        each.id
                        for each in (*phases[index::-1], *phases)
                        if each.id in before
                    ),
                    None,
                )
                self._copy_light(phase.id, known, sent)

    def _forget_phase(self, phase: str) -> None:
        home = self.config.home
        self.changes["phases", phase] = None
        if phase in home.defaults.schedule:
            self.changes["defaults", "schedule", phase] = None
        defaults = home.defaults.heating
        if defaults is not None and phase in defaults.schedule:
            self.changes["defaults", "heating", "schedule", phase] = None
        for name, room in home.rooms.items():
            if room.heating is not None and phase in room.heating.schedule:
                self.changes["rooms", name, "heating", "schedule", phase] = None
            if phase in room.light:
                self.changes["rooms", name, "light", phase] = None
            if phase in room.schedule:
                self.changes["rooms", name, "schedule", phase] = None

    def _copy_light(self, phase: str, known: str | None, sent: set[RoomId]) -> None:
        for room in self.before.waiting_rooms:
            if known is not None and room.id not in sent:
                self._write_light(room.id, phase, room.applied[known])

    def _write_room(self, room: Room, phases: tuple[Phase, ...]) -> None:
        place = ("rooms", room.id)
        settings = self.config.settings_for(room.id)
        before = {each.id: each for each in self.before.rooms}.get(room.id)
        waiting = {each.id: each for each in self.before.waiting_rooms}.get(room.id)
        applied = (before or waiting or room).applied
        if room.name != (settings.name or room.id):
            self.changes[*place, "name"] = room.name
        if room.hold_seconds != settings.turn_off_after:
            self.changes[*place, "turn_off_after"] = duration(room.hold_seconds)
        for phase in phases:
            light = room.applied.get(phase.id)
            if light is None:
                raise HomeRejectedError(f"{room.name} has no light for {phase.name}")
            if light != applied.get(phase.id):
                self._write_light(room.id, phase.id, light)

    def _write_light(self, room: str, phase: str, light: RoomLight) -> None:
        settings = self.config.home.rooms[room]
        aliases = {str(lamp.hue): alias for alias, lamp in settings.lamps.items()}
        if light.hue_base is not None:
            entry = _hue_entry(light, aliases)
        else:
            lamps = {
                aliases[lamp]: _light_entry(own)
                for lamp, own in light.lamps.items()
                if lamp in aliases
            }
            entry = _light_entry(light, lamps or None)
        self.changes["rooms", room, "light", phase] = entry.model_dump(
            exclude_defaults=True
        )
        if phase in settings.schedule:
            self.changes["rooms", room, "schedule", phase] = None

    def _write_sensors(self, rooms: Iterable[Room]) -> None:
        owners = {}
        for name, settings in self.config.home.rooms.items():
            for alias, sensor in settings.sensors.items():
                owners[sensor.zigbee] = _Owner(name, alias)
        wanted = {}
        for room in rooms:
            wanted |= {sensor.id: room for sensor in room.sensors}
        for identifier, room in wanted.items():
            owner = owners.get(identifier)
            if owner is None or owner.room != room.id:
                self._assign(identifier, room, owner)
        sent = {room.id for room in rooms}
        for room in self.before.rooms:
            for sensor in room.sensors:
                if room.id in sent and sensor.id not in wanted:
                    name, alias = owners[sensor.id]
                    self.changes["rooms", name, "sensors", alias] = None

    def _assign(self, identifier: str, room: Room, owner: _Owner | None) -> None:
        home = self.config.home
        if room.id not in home.rooms:
            raise HomeRejectedError(
                f"{room.name} has no Hue room, so no sensor can light it"
            )
        found = {sensor.ieee: sensor for sensor in self.found.devices}.get(identifier)
        entry: dict[str, object] = {}
        if owner is not None:
            name, alias = owner
            sensor = home.rooms[name].sensors[alias]
            entry = sensor.model_dump(mode="json", exclude_unset=True, exclude={"spot"})
            self.changes["rooms", name, "sensors", alias] = None
        elif found is not None and found.detects not in (None, "climate"):
            entry = {"detects": found.detects}
        else:
            raise HomeRejectedError("This sensor is not known to Zigbee2MQTT")
        label = home.ids.names().get(identifier) or (
            found.name if found else identifier
        )
        taken = home.rooms[room.id].sensors
        alias = (
            owner.alias if owner and owner.alias not in taken else _free_alias(taken)
        )
        if found is not None and owner is None:
            alias = found.alias(room.name, taken)
        self.changes["ids", "zigbee", label] = identifier
        self.changes["rooms", room.id, "sensors", alias] = {**entry, "zigbee": label}


def _phase_entry(phase: Phase) -> _PhaseEntry:
    minutes = round(phase.start)
    clock = f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"
    return _PhaseEntry(
        at=clock if phase.sun is None else SUN_WORDS[phase.sun],
        name=None if phase.name == phase.id.capitalize() else phase.name,
        fade=duration(round(phase.fade) * 60),
    )


def _hue_entry(light: RoomLight, aliases: Mapping[str, str]) -> HueVariant:
    entry: dict[str, object] = {"base": light.hue_base}
    if light.absolute:
        entry["brightness"] = light.brightness
    elif light.brightness != 100:
        entry["brightness_factor"] = light.brightness / 100
    if light.dynamic:
        entry["dynamic"] = True
    if light.adaptive:
        entry["adaptive"] = True
    lamps: dict[str, object] = {}
    for key, own in light.lamps.items():
        if key not in aliases:
            raise HomeRejectedError("A Hue scene can only change lamps of its room")
        alias = aliases[key]
        if own.brightness == 0:
            lamps[alias] = "off"
        elif own.color is not None:
            lamps[alias] = {"brightness": own.brightness, "color": own.color}
        else:
            lamps[alias] = _light_entry(own).model_dump(exclude_none=True)
    if lamps:
        entry["lamps"] = lamps
    return HueVariant.model_validate(entry)


def _light_entry(
    light: Light, lamps: Mapping[str, _LightEntry] | None = None
) -> _LightEntry:
    return _LightEntry(
        brightness=round(light.brightness, 1),
        warmth=round(light.warmth, 1),
        lamps=lamps,
    )


def _free_alias(taken: Mapping[str, object]) -> str:
    number = 1
    while f"sensor-{number}" in taken:
        number += 1
    return f"sensor-{number}"
