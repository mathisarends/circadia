from collections.abc import Hashable
from datetime import time
from pathlib import Path
from typing import Annotated, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from circadia.domain import Policy

_DEFAULT_TIMEOUT_SECONDS = 120
_DEFAULT_OVERRIDE_TIMEOUT_SECONDS = 1800

type Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]*$")]
type Address = Annotated[str, Field(pattern=r"^0x[0-9a-f]{16}$")]
type Seconds = Annotated[float, Field(gt=0, allow_inf_nan=False)]
type Lux = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class MqttSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MQTT_", frozen=True, hide_input_in_errors=True)

    host: str = "localhost"
    port: int = Field(default=1883, ge=1, le=65535)
    username: str
    password: SecretStr


class HueSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HUE_", frozen=True, hide_input_in_errors=True)

    bridge_ip: Annotated[str, Field(min_length=1)]
    app_key: Annotated[SecretStr, Field(min_length=1)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Sensor(Model):
    """A Zigbee sensor; its payload keys come from the device's exposes unless set here."""

    role: Literal["motion", "presence"]
    field: str | None = Field(default=None, min_length=1)
    lux_field: str | None = Field(default=None, min_length=1)
    battery_field: str | None = Field(default=None, min_length=1)


class Defaults(Model):
    timeout: Seconds = _DEFAULT_TIMEOUT_SECONDS
    override_timeout: Seconds = _DEFAULT_OVERRIDE_TIMEOUT_SECONDS
    daylight: Lux = 150


class Scene(Model):
    brightness: float = Field(gt=0, le=100)
    kelvin: int = Field(ge=2000, le=6500)


class HueScene(Model):
    hue_scene_id: UUID


class _WithSchedule(Model):
    schedule: Annotated[dict[time, Name], Field(min_length=1)] | None = None

    @field_validator("schedule", mode="before")
    @classmethod
    def check_schedule_keys(cls, value: object) -> object:
        if isinstance(value, dict) and any(not isinstance(k, (str, time)) for k in value):
            raise ValueError('Quote schedule times in YAML, for example "18:30"')
        return value

    @field_validator("schedule")
    @classmethod
    def check_local_times(cls, value: dict[time, str] | None) -> dict[time, str] | None:
        if value is not None and any(start.tzinfo for start in value):
            raise ValueError("Use local wall times in the schedule")
        return value


class Room(_WithSchedule):
    sensors: Annotated[dict[Address, Sensor], Field(min_length=1)]
    light: UUID | None = None
    lights: Annotated[tuple[UUID, ...], Field(min_length=1)] | None = None
    timeout: Seconds | None = None
    override_timeout: Seconds | None = None
    daylight: Lux | None = None

    @model_validator(mode="after")
    def check_lights(self) -> Self:
        if (self.light is None) == (self.lights is None):
            raise ValueError("Specify either light or lights for the room")
        return self

    @property
    def light_ids(self) -> tuple[UUID, ...]:
        if self.light is not None:
            return (self.light,)
        assert self.lights is not None
        return self.lights


class Config(_WithSchedule):
    timezone: str
    defaults: Defaults = Defaults()
    rooms: Annotated[dict[Name, Room], Field(min_length=1)]
    scenes: Annotated[dict[Name, Scene | HueScene], Field(min_length=1)]

    @model_validator(mode="after")
    def check_references(self) -> Self:
        try:
            ZoneInfo(self.timezone)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError(f"Unknown timezone {self.timezone}") from exc
        self._check_scene_names("schedule", self.schedule)
        sensors: set[str] = set()
        lights: set[UUID] = set()
        for name, room in self.rooms.items():
            if room.schedule is None and self.schedule is None:
                raise ValueError(f"rooms.{name} needs a schedule or a shared schedule")
            self._check_scene_names(f"rooms.{name}.schedule", room.schedule)
            if not sensors.isdisjoint(room.sensors):
                raise ValueError("Each sensor and light must belong to a single room")
            for light in room.light_ids:
                if light in lights:
                    raise ValueError("Each sensor and light must belong to a single room")
                lights.add(light)
            sensors.update(room.sensors)
        return self

    def can_reload_plan_from(self, candidate: Self) -> bool:
        """Whether the running service can adopt the candidate without rewiring rooms."""
        return _setup(self) == _setup(candidate)

    def policies(self) -> dict[str, Policy]:
        return {name: self._policy(room) for name, room in self.rooms.items()}

    def _check_scene_names(self, location: str, schedule: dict[time, str] | None) -> None:
        if schedule is None:
            return
        unknown = set(schedule.values()) - self.scenes.keys()
        if unknown:
            raise ValueError(f"{location} references unknown scenes: {', '.join(sorted(unknown))}")

    def _policy(self, room: Room) -> Policy:
        schedule = room.schedule if room.schedule is not None else self.schedule
        assert schedule is not None
        return Policy(
            sensors=frozenset(room.sensors),
            presence=frozenset(
                address for address, sensor in room.sensors.items() if sensor.role == "presence"
            ),
            vacancy_timeout_seconds=self.defaults.timeout if room.timeout is None else room.timeout,
            scene_pause_seconds=(
                self.defaults.override_timeout
                if room.override_timeout is None
                else room.override_timeout
            ),
            daylight=self.defaults.daylight if room.daylight is None else room.daylight,
            schedule=tuple(sorted(schedule.items())),
        )


# SafeLoader supplies PyYAML's safe constructors through its inherited mixins.
class ConfigLoader(yaml.SafeLoader):  # pylint: disable=too-many-ancestors
    """Catch duplicate keys before PyYAML silently replaces the first value."""

    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict[Hashable, object]:
        merged = any(key.tag == "tag:yaml.org,2002:merge" for key, _ in node.value)
        mapping = super().construct_mapping(node, deep)
        if not merged and len(mapping) != len(node.value):
            raise ValueError(f"Duplicate YAML key near line {node.start_mark.line + 1}")
        return mapping


def load(path: Path) -> Config:
    return parse_config(path.read_text(encoding="utf-8-sig"))


def parse_config(source: str) -> Config:
    return Config.model_validate(yaml.load(source, Loader=ConfigLoader))


def _setup(config: Config) -> dict[str, object]:
    return config.model_dump(
        exclude={"scenes": True, "schedule": True, "rooms": {"__all__": {"schedule"}}}
    )
