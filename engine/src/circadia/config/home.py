from __future__ import annotations

import copy
from collections.abc import Collection, Mapping
from ipaddress import IPv4Address
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import Discriminator, Field, Tag, model_validator

from circadia.config.behavior import Behavior, HueVariant, Light, PhaseLight, Rule
from circadia.config.types import (
    Address,
    Duration,
    HueId,
    Label,
    Lux,
    Model,
    Name,
    PhaseStart,
    Shorthand,
    Wait,
    ZigbeeId,
    advise,
)


class Phase(Model):
    """A part of the day that every room shares."""

    at: PhaseStart = Field(description="A local time, sunrise or sunset.")
    name: str | None = Field(
        default=None, min_length=1, description="The name people read."
    )
    fade: Duration | None = Field(
        default=None,
        description=(
            "How long the light takes to change. Overrides phase_change of the rooms."
        ),
    )


class Location(Model):
    latitude: float = Field(ge=-90, le=90, strict=True)
    longitude: float = Field(ge=-180, le=180, strict=True)


class Lamp(Model):
    hue: HueId = Field(description="The name of the lamp in Hue.")
    spot: Name | None = Field(
        default=None, description="Where in the room the lamp stands."
    )
    tone: Literal["fixed"] | None = Field(
        default=None,
        description="The lamp can only be dimmed. Circadia sends it no color.",
    )


class SensorSettings(Model):
    detects: Literal["motion", "presence", "daylight", "climate"] = Field(
        description="A daylight sensor must not see the lamps of its room."
    )
    spot: Name | None = Field(
        default=None, description="Which part of the room it watches."
    )
    field: str | None = Field(
        default=None, min_length=1, description="Zigbee2MQTT property to read instead."
    )
    lux_field: str | None = Field(
        default=None,
        min_length=1,
        description="Zigbee2MQTT property for the light level.",
    )
    battery_field: str | None = Field(
        default=None, min_length=1, description="Zigbee2MQTT property for the battery."
    )


class Sensor(SensorSettings):
    zigbee: ZigbeeId = Field(description="The name of the device in Zigbee2MQTT.")

    @property
    def activity(self) -> bool:
        return self.detects in ("motion", "presence")


class Ventilation(Model):
    """Compare indoor moisture with current Open-Meteo conditions at location."""

    outdoor: Literal["open_meteo"]
    humidity_above: float = Field(default=60, gt=0, lt=100, strict=True)
    humidity_below: float = Field(default=55, gt=0, lt=100, strict=True)
    after: Wait = 600
    remind_after: Wait = 3600
    min_difference: float = Field(
        default=1, gt=0, le=50, strict=True, description="Drying margin in g/m³."
    )

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.humidity_below >= self.humidity_above:
            raise advise("Set humidity_below lower than humidity_above.")
        return self


class Thermostat(Model):
    zigbee: ZigbeeId


class Person(Model):
    """A stable local ID links optional phones and recognized speech."""

    devices: tuple[Label, ...] = ()


class Presence(Model):
    """Home occupancy is independent of motion in individual rooms."""

    devices: tuple[Label, ...] = ()
    away_after: Wait = 1200
    people: Mapping[Name, Person] = Field(default_factory=dict)
    accept_speakers: bool = False
    infer_single_occupant: bool = False

    @model_validator(mode="after")
    def unique_devices(self) -> Self:
        if len(set(map(str.casefold, self.devices))) != len(self.devices):
            raise advise("Use each FRITZ!Box device name only once.")
        phones = self.personal_devices()
        if len(set(phones)) != len(phones):
            raise advise("Assign each phone to only one person.")
        if self.accept_speakers and not self.people:
            raise advise("List the speakers under presence.people.")
        if self.infer_single_occupant and (
            not self.people or any(not p.devices for p in self.people.values())
        ):
            raise advise("Room estimates require a phone for every person.")
        return self

    def personal_devices(self) -> tuple[str, ...]:
        names: list[str] = []
        for profile in self.people.values():
            names.extend(map(str.casefold, profile.devices))
        return tuple(names)


class Sonos(Model):
    """Observe playback and optionally pause groups on departure."""

    rooms: Mapping[Name, Label] = Field(
        default_factory=dict,
        description="Map Circadia room IDs to exact Sonos room names for the timeline.",
    )
    pause_on_leave: tuple[Label, ...] | None = Field(
        default=None, min_length=1, description="Exact room names from the Sonos app."
    )
    after: Wait = Field(default=120, description="How long all phones must be away.")
    speaker_ip: IPv4Address | None = Field(
        default=None,
        description="Ask this speaker for groups instead of using multicast.",
    )

    @model_validator(mode="after")
    def unique_rooms(self) -> Self:
        if not self.rooms and not self.pause_on_leave:
            raise advise("Set sonos.rooms or sonos.pause_on_leave.")
        for names in (self.rooms.values(), self.pause_on_leave or ()):
            if len(set(map(str.casefold, names))) != len(names):
                raise advise("Use each Sonos room name only once.")
        return self


class Equipment(Model):
    """What is in a room. Defaults cannot set it because it belongs to one room."""

    name: str | None = Field(
        default=None, min_length=1, description="The name people read."
    )
    hue_room: HueId | None = Field(
        default=None,
        description="The name of the Hue room that circadia sync compares.",
    )
    spots: tuple[Name, ...] = Field(
        default=(),
        description="Places in the room that lamps, sensors and rules refer to.",
    )
    dark_below_lux: Lux = Field(
        default=100,
        description="Light level below which the room is dark. See circadia calibrate.",
    )
    hysteresis_lux: Lux = Field(
        default=10,
        description="How far above that level a dark room counts as bright again.",
    )
    bright_above_lux: Lux | None = Field(
        default=None,
        description="Light level at which adaptive lamps reach their bright setting.",
    )
    adaptive_step_lux: Lux = Field(
        default=5, description="Smaller changes in daylight leave adaptive lamps alone."
    )
    max_age: Wait = Field(
        default=300, description="How long a light level stays valid."
    )
    daylight_from: Name | None = Field(
        default=None, description="Which sensor to use if several report a light level."
    )
    lamps: Mapping[Name, Lamp] = Field(default_factory=dict)
    thermostats: Mapping[Name, Thermostat] = Field(default_factory=dict)
    ventilation: Ventilation | None = None
    sensors: Mapping[Name, Sensor] = Field(default_factory=dict)
    hue_scenes: Mapping[Name, HueId] = Field(
        default_factory=dict,
        description=(
            "Scenes of the Hue room by their name in Hue, for schedules and modes."
        ),
    )


def _scene_kind(value: object) -> str:
    if isinstance(value, HueVariant) or (
        isinstance(value, dict) and isinstance(value.get("base"), str)
    ):
        return "@hue"
    return "@light"


type SceneChoice[T] = Annotated[
    Annotated[T, Tag("@light")] | Annotated[HueVariant, Tag("@hue")],
    Discriminator(_scene_kind),
]


class HomeRoom(Behavior, Equipment):
    """A room with its lamps and sensors, and where it differs from the defaults."""

    @property
    def climate_sensor(self) -> str | None:
        return next(
            (s.zigbee for s in self.sensors.values() if s.detects == "climate"), None
        )

    profile: (
        Literal["hallway", "living", "bedroom", "bathroom", "kitchen", "office"] | None
    ) = Field(
        default=None,
        description="A room timeout between defaults and explicit room settings.",
    )
    light: Mapping[Name, SceneChoice[PhaseLight]] = Field(
        default_factory=dict,
        description=(
            "The light of each phase. Takes the place of its entry in the schedule."
        ),
    )
    rules: tuple[Rule, ...] = Field(
        default=(), description="For each lamp the topmost matching rule wins."
    )
    scenes: Mapping[Name, SceneChoice[dict[Name, Light]]] = Field(
        default_factory=dict,
        description=(
            "A Hue variant or a map of lamp settings. Lamps missing from a map are "
            "off, except in rules. A variant keeps the other lights of its base."
        ),
    )

    def with_scheduled_light(self, phases: Collection[str]) -> HomeRoom:
        scheduled = {
            phase: _light_scene(phase) for phase in self.light if phase in phases
        }
        return copy.replace(self, schedule={**self.schedule, **scheduled})


class Ignored(Model):
    """Hardware that circadia sync no longer proposes."""

    hue: UUID | None = None
    zigbee: Address | None = None


class Ids(Model):
    """Which device each name stands for. circadia init and sync keep this list."""

    hue_rooms: Mapping[Label, UUID] = Field(default_factory=dict)
    hue_lamps: Mapping[Label, UUID] = Field(default_factory=dict)
    hue_scenes: Mapping[Label, dict[Label, UUID]] = Field(
        default_factory=dict, description="The scenes of each Hue room."
    )
    zigbee: Mapping[Label, Address] = Field(default_factory=dict)

    def table(self, kind: str, *within: str) -> Mapping[str, UUID | str]:
        tables: dict[str, Any] = dict(self)
        found = tables[kind]
        for room in within:
            found = found.get(room, {})
        return found

    def names(self) -> dict[str, str]:
        names_by_id: dict[str, str] = {}
        for kind, table in self:
            for names in table.values() if kind == "hue_scenes" else [table]:
                by_id = {str(identifier): name for name, identifier in names.items()}
                names_by_id.update(by_id)
        return names_by_id


class Home(Model):
    presence: Presence = Field(default_factory=Presence)
    sonos: Sonos | None = None
    timezone: str = Field(description="IANA name, for example Europe/Berlin.")
    location: Location | None = Field(
        default=None, description="For solar phases and optional Open-Meteo weather."
    )
    phases: Mapping[Name, Annotated[Phase, Shorthand("at")]] = Field(
        default_factory=dict,
        description=(
            "When each part of the day begins, as evening: sunset or with a fade."
        ),
    )
    scenes: Mapping[Name, Light] = Field(
        default_factory=dict, description="One light for every lamp of a room."
    )
    defaults: Behavior = Field(
        default=Behavior(), description="What every room inherits."
    )
    rooms: Mapping[Name, HomeRoom]
    ignored: Mapping[Name, Ignored] = Field(
        default_factory=dict,
        description="Devices that circadia sync no longer proposes.",
    )
    ids: Ids = Field(
        default_factory=Ids, description="The ID of each name in this file."
    )


def light_scenes(room: HomeRoom) -> dict[str, PhaseLight | HueVariant]:
    return {_light_scene(phase): light for phase, light in room.light.items()}


def _light_scene(phase: str) -> str:
    return f"light.{phase}"
