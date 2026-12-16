"""The layout of the YAML file: one home with its rooms."""

from collections.abc import Mapping
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from circadia.config.behavior import Behavior, Light, Rule
from circadia.config.types import (
    Address,
    HueId,
    Label,
    Lux,
    Model,
    Name,
    PhaseStart,
    Wait,
    ZigbeeId,
)


class Location(Model):
    latitude: float = Field(ge=-90, le=90, strict=True)
    longitude: float = Field(ge=-180, le=180, strict=True)


class Lamp(Model):
    hue: HueId = Field(description="The name of the lamp in Hue.")
    spot: Name | None = Field(default=None, description="Where in the room the lamp stands.")
    tone: Literal["fixed"] | None = Field(
        default=None, description="The lamp can only be dimmed. Circadia sends it no color."
    )


class Sensor(Model):
    zigbee: ZigbeeId = Field(description="The name of the device in Zigbee2MQTT.")
    detects: Literal["motion", "presence", "daylight"] = Field(
        description="A daylight sensor must not see the lamps of its room."
    )
    spot: Name | None = Field(default=None, description="Which part of the room it watches.")
    field: str | None = Field(
        default=None, min_length=1, description="Zigbee2MQTT property to read instead."
    )
    lux_field: str | None = Field(
        default=None, min_length=1, description="Zigbee2MQTT property for the light level."
    )
    battery_field: str | None = Field(
        default=None, min_length=1, description="Zigbee2MQTT property for the battery."
    )


class Equipment(Model):
    """What is in a room. These facts belong to one room, so defaults cannot set them."""

    name: str | None = Field(default=None, min_length=1, description="The name people read.")
    hue_room: HueId | None = Field(
        default=None, description="The name of the Hue room that circadia sync compares."
    )
    spots: tuple[Name, ...] = Field(
        default=(), description="Places in the room that lamps, sensors and rules refer to."
    )
    dark_below_lux: Lux = Field(
        default=100, description="Light level below which the room is dark. See circadia calibrate."
    )
    hysteresis_lux: Lux = Field(
        default=10, description="How far above that level a dark room counts as bright again."
    )
    bright_above_lux: Lux | None = Field(
        default=None, description="Light level at which adaptive lamps reach their bright setting."
    )
    adaptive_step_lux: Lux = Field(
        default=5, description="Smaller changes in daylight leave adaptive lamps alone."
    )
    max_age: Wait = Field(default=300, description="How long a light level stays valid.")
    daylight_from: Name | None = Field(
        default=None, description="Which sensor to use if several report a light level."
    )
    lamps: dict[Name, Lamp] = Field(default_factory=dict)
    sensors: dict[Name, Sensor] = Field(default_factory=dict)
    hue_scenes: dict[Name, HueId] = Field(
        default_factory=dict,
        description="Scenes of the Hue room by their name in Hue, for schedules and modes.",
    )


class HomeRoom(Behavior, Equipment):
    """A room with its lamps and sensors, and where it differs from the defaults."""

    rules: tuple[Rule, ...] = Field(
        default=(), description="For each lamp the topmost matching rule wins."
    )
    scenes: dict[Name, dict[Name, Light]] = Field(
        default_factory=dict,
        description=(
            "Lights for the lamps of this room. Lamps that a scene leaves out are off. In a "
            "rule they stay as they are."
        ),
    )


class Ignored(Model):
    """Hardware that circadia sync no longer proposes."""

    hue: UUID | None = None
    zigbee: Address | None = None


class Ids(Model):
    """Which device each name stands for. circadia init and sync keep this list."""

    hue_rooms: dict[Label, UUID] = Field(default_factory=dict)
    hue_lamps: dict[Label, UUID] = Field(default_factory=dict)
    hue_scenes: dict[Label, dict[Label, UUID]] = Field(
        default_factory=dict, description="The scenes of each Hue room."
    )
    zigbee: dict[Label, Address] = Field(default_factory=dict)

    def table(self, kind: str, *within: str) -> Mapping[str, UUID | str]:
        """One list of names, such as table("hue_lamps") or table("hue_scenes", "Flur")."""
        tables: dict[str, Any] = dict(self)
        found = tables[kind]
        for room in within:
            found = found.get(room, {})
        return found

    def names(self) -> dict[str, str]:
        """Each name by the ID it stands for."""
        found: dict[str, str] = {}
        for kind, table in self:
            for names in table.values() if kind == "hue_scenes" else [table]:
                found.update({str(identifier): name for name, identifier in names.items()})
        return found


class _History(Model):
    """Local event history. Omit history to leave recording disabled."""

    path: str = Field(min_length=1, pattern=r"\S", description="SQLite file on a writable volume.")
    api: bool = Field(
        default=False, strict=True, description="Allow screens to read event summaries."
    )
    keep: str = Field(
        default="365d", pattern=r"^[1-9][0-9]{0,4}d$", description="Whole days to keep."
    )


class Home(Model):
    history: _History | None = None
    timezone: str = Field(description="IANA name, for example Europe/Berlin.")
    location: Location | None = Field(default=None, description="For sunrise and sunset.")
    phases: dict[Name, PhaseStart] = Field(default_factory=dict)
    scenes: dict[Name, Light] = Field(
        default_factory=dict, description="One light for every lamp of a room."
    )
    defaults: Behavior = Field(default=Behavior(), description="What every room inherits.")
    rooms: dict[Name, HomeRoom]
    ignored: dict[Name, Ignored] = Field(
        default_factory=dict, description="Devices that circadia sync no longer proposes."
    )
    ids: Ids = Field(default_factory=Ids, description="The ID of each name in this file.")
