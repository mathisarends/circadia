import re
from collections.abc import Callable, Hashable
from datetime import date, datetime, time
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from astral import Observer
from astral.sun import sunrise, sunset
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    WithJsonSchema,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from circadia.controls import AdaptivePlan, Bounds, Source
from circadia.domain import Daylight, Policy, Schedule, Transitions, scheduled_at
from circadia.lighting import RoomRules, ZoneRule

_DEFAULT_TIMEOUT_SECONDS = 120
_DEFAULT_OVERRIDE_TIMEOUT_SECONDS = 1800

type Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]*$")]
type Address = Annotated[str, Field(pattern=r"^0x[0-9a-f]{16}$")]
_DURATION = r"^([0-9]+(?:\.[0-9]+)?)(ms|s|m|h)$"
_UNITS = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}

type DurationString = Annotated[str, Field(pattern=_DURATION)]
type Duration = Annotated[
    float,
    Field(strict=True, ge=0, allow_inf_nan=False),
    BeforeValidator(_seconds, json_schema_input_type=float | DurationString),
]
type Seconds = Annotated[Duration, Field(gt=0)]
type Lux = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
type Brightness = Annotated[float, Field(strict=True, gt=0, le=100)]
type Kelvin = Annotated[int, Field(strict=True, ge=2000, le=6500)]
type LightRef = UUID | Name
type WallTime = Annotated[
    time,
    WithJsonSchema(
        {"type": "string", "pattern": r"^([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9](\.[0-9]+)?)?$"}
    ),
]
type PhaseStart = Literal["sunrise", "sunset"] | WallTime


def _seconds(value: object) -> object:
    if isinstance(value, str) and (match := re.fullmatch(_DURATION, value)):
        return float(match[1]) * _UNITS[match[2]]
    return value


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
    role: Literal["motion", "presence", "daylight"]
    field: str | None = Field(default=None, min_length=1)
    lux_field: str | None = Field(default=None, min_length=1)
    battery_field: str | None = Field(default=None, min_length=1)


class Device(Model):
    ieee: Address
    field: str | None = Field(default=None, min_length=1)
    lux_field: str | None = Field(default=None, min_length=1)
    battery_field: str | None = Field(default=None, min_length=1)


class Location(Model):
    latitude: float = Field(ge=-90, le=90, strict=True)
    longitude: float = Field(ge=-180, le=180, strict=True)


class Fades(Model):
    enter: Duration = 0
    leave: Duration = 0
    phase_change: Duration = 0


class DaylightRule(Model):
    sensor: Name | None = None
    below_lux: Lux
    max_age: Seconds = 300
    hysteresis_lux: Lux = 10


class Defaults(Model):
    timeout: Seconds = _DEFAULT_TIMEOUT_SECONDS
    override_timeout: Seconds = _DEFAULT_OVERRIDE_TIMEOUT_SECONDS
    manual_override: Literal["until_vacant"] | Seconds = "until_vacant"
    daylight: Lux | DaylightRule = 150
    transitions: Fades = Fades()


class Scene(Model):
    brightness: Brightness
    kelvin: Kelvin


class Lamp(Model):
    brightness: Brightness
    kelvin: Kelvin | None = None
    color: Annotated[str, Field(pattern="^#[0-9a-fA-F]{6}$")] | None = None

    @model_validator(mode="after")
    def check_color(self) -> Self:
        if self.kelvin is not None and self.color is not None:
            raise ValueError("A lamp takes either kelvin or color")
        return self


class Unlit(Model):
    power: Literal[False]

    @field_validator("power", mode="before")
    @classmethod
    def check_off(cls, value: object) -> object:
        if value is not False:
            raise ValueError("An unlit lamp requires power: false")
        return value


class HueScene(Model):
    hue_scene_id: UUID


type Lighting = Scene | HueScene | Annotated[dict[Name, Lamp | Unlit], Field(min_length=1)]


class LightingRule(Model):
    scene: Name = Field(description="Shared preset or lamp recipe covering the zone lights.")
    after: Duration = Field(default=0, description="Continuous occupancy before the rule applies.")
    phases: frozenset[Name] = Field(
        default_factory=frozenset, description="Empty matches any phase."
    )
    priority: int = Field(
        default=0,
        strict=True,
        description="Highest wins per lamp. Overlapping rules must have different priorities.",
    )


class Zone(Model):
    sensors: tuple[Name, ...] = Field(min_length=1, description="Any of these room detectors.")
    lights: tuple[Name, ...] = Field(min_length=1, description="Named lights in this room.")
    rules: dict[Name, LightingRule] = Field(min_length=1)


class ContextSource(Model):
    states: dict[Name, Name | None] = Field(min_length=1)
    priority: int = Field(default=0, strict=True)
    debounce: Duration = 0
    ttl: Seconds

    @model_validator(mode="after")
    def check_lifetime(self) -> Self:
        if self.ttl <= self.debounce:
            raise ValueError("Context ttl must exceed debounce")
        return self


class Limits(Model):
    brightness: tuple[Brightness, Brightness]
    kelvin: tuple[Kelvin, Kelvin]

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        if self.brightness[0] > self.brightness[1] or self.kelvin[0] > self.kelvin[1]:
            raise ValueError("Specify adaptive bounds in increasing order")
        return self


class Adaptive(Limits):
    independent_sensor: Name = Field(description="Daylight sensor shielded from this room's lamps.")
    target_lux: Lux = Field(gt=0)
    phases: dict[Name, Limits] = Field(default_factory=dict)
    interval: Duration = Field(default=10, ge=2)
    hysteresis_lux: Lux = 5

    @model_validator(mode="after")
    def check_deadband(self) -> Self:
        if self.hysteresis_lux >= self.target_lux:
            raise ValueError("Adaptive hysteresis must be below target_lux")
        return self


class _WithSchedule(Model):
    schedule: Annotated[dict[WallTime, Name], Field(min_length=1)] | None = None

    @field_validator("schedule", mode="before")
    @classmethod
    def check_schedule_keys(cls, value: object) -> object:
        if isinstance(value, dict):
            keys = [_wall_time(key) for key in value]
            if len(set(keys)) != len(keys):
                raise ValueError("Duplicate schedule time")
        return value

    @field_validator("schedule")
    @classmethod
    def check_local_times(cls, value: dict[time, str] | None) -> dict[time, str] | None:
        if value is not None and any(start.tzinfo for start in value):
            raise ValueError("Use local wall times in the schedule")
        return value


class Room(_WithSchedule):
    sensors: Annotated[dict[Address, Sensor], Field(default_factory=dict)]
    motion: tuple[Name, ...] = ()
    presence: tuple[Name, ...] = ()
    light: LightRef | None = None
    lights: Annotated[tuple[LightRef, ...], Field(min_length=1)] | None = None
    timeout: Seconds | None = None
    vacant_after: Seconds | None = None
    override_timeout: Seconds | None = None
    manual_override: Literal["until_vacant"] | Seconds | None = None
    daylight: Lux | DaylightRule | None = None
    transitions: Fades | None = None
    scenes: Annotated[dict[Name, Name], Field(default_factory=dict)]
    modes: Annotated[dict[Name, Name], Field(default_factory=dict)]
    contexts: dict[Name, ContextSource] = Field(default_factory=dict)
    adaptive: Adaptive | None = None
    zones: dict[Name, Zone] = Field(default_factory=dict)
    replace_schedule: bool = False

    @model_validator(mode="after")
    def check_room(self) -> Self:
        if (self.light is None) == (self.lights is None):
            raise ValueError("Specify either light or lights for the room")
        if self.timeout is not None and self.vacant_after is not None:
            raise ValueError("Specify either timeout or vacant_after")
        if self.replace_schedule and (not self.schedule or self.scenes):
            raise ValueError("replace_schedule requires a schedule without phase overrides")
        return self


class Config(_WithSchedule):
    timezone: str
    location: Location | None = None
    defaults: Defaults = Defaults()
    rooms: Annotated[dict[Name, Room], Field(min_length=1)]
    scenes: Annotated[dict[Name, Lighting], Field(min_length=1)]
    devices: Annotated[dict[Name, Device], Field(default_factory=dict)]
    lights: Annotated[dict[Name, UUID], Field(default_factory=dict)]
    phases: Annotated[dict[Name, PhaseStart], Field(default_factory=dict)]

    @field_validator("phases", mode="before")
    @classmethod
    def check_phases(cls, value: object) -> object:
        if isinstance(value, dict):
            starts = []
            for start in value.values():
                starts.append(start if start in ("sunrise", "sunset") else _wall_time(start))
            if len(set(starts)) != len(starts):
                raise ValueError("Duplicate phase start")
        return value

    @model_validator(mode="after")
    def check_references(self) -> Self:
        try:
            ZoneInfo(self.timezone)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError(f"Unknown timezone {self.timezone}") from exc
        solar = [start for start in self.phases.values() if isinstance(start, str)]
        if solar and self.location is None:
            raise ValueError("Solar phases require location.latitude and location.longitude")
        if solar and len(solar) == len(self.phases) and not self.schedule:
            raise ValueError("Include a fixed phase for days without sunrise or sunset")
        if self.schedule:
            self._check_scene_names("schedule", self.schedule)
        for key, scene in self.scenes.items():
            if isinstance(scene, dict) and not scene.keys() <= self.lights.keys():
                raise ValueError(f"scenes.{key} contains unknown lights")
        sensors: set[str] = set()
        lights: set[UUID] = set()
        for name, room in self.rooms.items():
            self._check_room_plan(name, room)
            assigned = self.sensors_for(name)
            if not any(sensor.role != "daylight" for sensor in assigned.values()):
                raise ValueError(f"rooms.{name} needs a motion or presence sensor")
            if not sensors.isdisjoint(assigned):
                raise ValueError("Each sensor must belong to a single room")
            sensors.update(assigned)
            for light in self.lights_for(name):
                if light in lights:
                    raise ValueError("Each light must belong to a single room")
                lights.add(light)
        return self

    def sensors_for(self, name: str) -> dict[str, Sensor]:
        room = self.rooms[name]
        result = dict(room.sensors)
        for role, aliases in (("motion", room.motion), ("presence", room.presence)):
            for alias in aliases:
                device = self._device(name, alias)
                if device.ieee in result:
                    raise ValueError(f"rooms.{name} repeats sensor {alias}")
                result[device.ieee] = _sensor(device, role)
        rule = room.daylight if room.daylight is not None else self.defaults.daylight
        if isinstance(rule, DaylightRule) and rule.sensor:
            device = self._device(name, rule.sensor)
            result.setdefault(device.ieee, _sensor(device, "daylight"))
        return result

    def lights_for(self, name: str) -> tuple[UUID, ...]:
        room = self.rooms[name]
        refs = (room.light,) if room.light is not None else room.lights
        assert refs is not None
        result = []
        for ref in refs:
            if isinstance(ref, str) and ref in self.lights:
                result.append(self.lights[ref])
            else:
                try:
                    result.append(UUID(str(ref)))
                except ValueError as exc:
                    raise ValueError(f"rooms.{name} references unknown light {ref}") from exc
        return tuple(result)

    def supports_scene(self, room: str, scene: str) -> bool:
        definition = self.scenes.get(scene)
        if isinstance(definition, dict):
            targets = [self.lights[key] for key in definition]
            return sorted(targets) == sorted(self.lights_for(room))
        return definition is not None

    def can_reload_plan_from(self, candidate: Self) -> bool:
        if self.timezone != candidate.timezone or self.lights != candidate.lights:
            return False
        if self.rooms.keys() != candidate.rooms.keys():
            return False
        return all(
            self.sensors_for(room) == candidate.sensors_for(room)
            and self.lights_for(room) == candidate.lights_for(room)
            for room in self.rooms
        )

    def policies(self) -> dict[str, Policy]:
        return {name: self._policy(name, room) for name, room in self.rooms.items()}

    def _device(self, name: str, alias: str) -> Device:
        if alias not in self.devices:
            raise ValueError(f"rooms.{name} references unknown sensor {alias}")
        return self.devices[alias]

    def _check_scene_names(self, location: str, schedule: dict[time, str]) -> None:
        unknown = set(schedule.values()) - self.scenes.keys()
        if unknown:
            raise ValueError(f"{location} references unknown scenes: {', '.join(sorted(unknown))}")

    def _check_room_plan(self, name: str, room: Room) -> None:
        if room.schedule:
            self._check_scene_names(f"rooms.{name}.schedule", room.schedule)
        if room.scenes.keys() - self.phases.keys():
            raise ValueError(f"rooms.{name}.scenes contains unknown phases")
        plan = self._plan(room)
        if not plan:
            raise ValueError(f"rooms.{name} needs a schedule or a shared schedule")
        for scene in (*plan.values(), *room.modes.values()):
            if not self.supports_scene(name, scene):
                raise ValueError(
                    f"rooms.{name} needs an existing scene targeting this room: {scene}"
                )
        self._zone_rules(name, room)
        for key, source in room.contexts.items():
            if any(mode and mode not in room.modes for mode in source.states.values()):
                raise ValueError(f"rooms.{name}.contexts.{key} references unknown mode")
        if room.adaptive:
            rule = room.daylight if room.daylight is not None else self.defaults.daylight
            if (
                not isinstance(rule, DaylightRule)
                or rule.sensor != room.adaptive.independent_sensor
            ):
                raise ValueError(f"rooms.{name}.adaptive requires an independent daylight.sensor")
            if room.adaptive.phases.keys() - self.phases.keys():
                raise ValueError(f"rooms.{name}.adaptive references unknown phases")

    def _adaptive_plan(self, spec: Adaptive | None) -> AdaptivePlan | None:
        if spec is None:
            return None
        return AdaptivePlan(
            spec.target_lux,
            Bounds(spec.brightness, spec.kelvin),
            tuple((key, Bounds(v.brightness, v.kelvin)) for key, v in spec.phases.items()),
            spec.interval,
            spec.hysteresis_lux,
            frozenset(key for key, value in self.scenes.items() if isinstance(value, HueScene)),
        )

    def _zone_rules(self, name: str, room: Room) -> tuple[ZoneRule, ...]:
        if not room.zones:
            return ()
        sensors = self.sensors_for(name)
        lamps = set(self.lights_for(name))
        rules: list[ZoneRule] = []
        for key, zone in room.zones.items():
            path = f"rooms.{name}.zones.{key}"
            addresses = frozenset(self._device(name, alias).ieee for alias in zone.sensors)
            if len(addresses) != len(zone.sensors) or any(
                address not in sensors or sensors[address].role == "daylight"
                for address in addresses
            ):
                raise ValueError(
                    f"{path} requires distinct motion or presence sensors in this room"
                )
            targets = {self.lights.get(alias) for alias in zone.lights}
            if len(targets) != len(zone.lights) or not targets <= lamps:
                raise ValueError(f"{path} requires distinct named lights in this room")
            lights = tuple(str(self.lights[alias]) for alias in zone.lights)
            for label, spec in zone.rules.items():
                rule = ZoneRule(
                    f"{key}.{label}",
                    addresses,
                    lights,
                    spec.scene,
                    spec.priority,
                    spec.after,
                    spec.phases,
                )
                self._validate_rule(name, rule, rules)
                rules.append(rule)
        return tuple(sorted(rules, key=lambda rule: rule.priority, reverse=True))

    def _validate_rule(self, room: str, rule: ZoneRule, previous: list[ZoneRule]) -> None:
        path = f"rooms.{room}.zones.{rule.name}"
        if rule.phases - self.phases.keys():
            raise ValueError(f"{path} references unknown phases")
        scene = self.scenes.get(rule.scene)
        if isinstance(scene, dict):
            ids = {str(self.lights[key]) for key in scene}
            if (
                len(ids) != len(scene)
                or not ids.issubset(map(str, self.lights_for(room)))
                or not ids.issuperset(rule.lights)
            ):
                raise ValueError(f"{path} needs a recipe covering its zone lights in this room")
        elif not isinstance(scene, Scene):
            raise ValueError(f"{path} needs a preset or lamp recipe, got {rule.scene}")
        for other in previous:
            if rule.conflicts(other):
                raise ValueError(f"{path} and {other.name} share lights at the same priority")

    def _plan(self, room: Room) -> dict[PhaseStart, str]:
        plan: dict[PhaseStart, str] = {}
        if not room.replace_schedule:
            for phase, start in self.phases.items():
                plan[start] = room.scenes.get(phase, phase)
            if self.schedule:
                plan.update(self.schedule.items())
        if room.schedule:
            plan.update(room.schedule.items())
        return plan

    def _policy(self, name: str, room: Room) -> Policy:
        plan = self._plan(room)
        assigned = self.sensors_for(name)
        manual = room.manual_override or self.defaults.manual_override
        daylight = room.daylight if room.daylight is not None else self.defaults.daylight
        ambient = Daylight()
        if isinstance(daylight, DaylightRule):
            source = self.devices[daylight.sensor].ieee if daylight.sensor else None
            ambient = Daylight(source, daylight.max_age, daylight.hysteresis_lux)
            daylight = daylight.below_lux
        fades = self.defaults.transitions
        if room.transitions is not None:
            fades = fades.model_copy(update=room.transitions.model_dump(exclude_unset=True))
        fixed, calendar = self._calendar(plan)
        return Policy(
            lights=tuple(map(str, self.lights_for(name))),
            rules=self._room_rules(name, room),
            sensors=frozenset(
                address for address, sensor in assigned.items() if sensor.role != "daylight"
            ),
            presence=frozenset(
                address for address, sensor in assigned.items() if sensor.role == "presence"
            ),
            vacancy_timeout_seconds=room.vacant_after or room.timeout or self.defaults.timeout,
            scene_pause_seconds=room.override_timeout or self.defaults.override_timeout,
            daylight=daylight,
            schedule=fixed,
            calendar=calendar,
            ambient=ambient,
            modes=tuple(room.modes.items()),
            manual_seconds=None if manual == "until_vacant" else manual,
            transitions=Transitions(fades.enter, fades.leave, fades.phase_change),
        )

    def _room_rules(self, name: str, room: Room) -> RoomRules:
        ordered = sorted(room.contexts.items(), key=lambda pair: (-pair[1].priority, pair[0]))
        return RoomRules(
            zones=self._zone_rules(name, room),
            sources=tuple(
                Source(key, tuple(spec.states.items()), spec.debounce, spec.ttl)
                for key, spec in ordered
            ),
            adaptive=self._adaptive_plan(room.adaptive),
            phase_at=self._phase_clock() if (room.zones or room.adaptive) and self.phases else None,
        )

    def _calendar(
        self, plan: dict[PhaseStart, str]
    ) -> tuple[Schedule, Callable[[date], Schedule] | None]:
        fixed = tuple(sorted((t, value) for t, value in plan.items() if isinstance(t, time)))
        if len(fixed) == len(plan):
            return fixed, None
        location = self.location
        assert location is not None

        @lru_cache(maxsize=3)
        def daily(day: date) -> Schedule:
            return _solar_schedule(day, self.timezone, location, plan)

        return fixed, daily

    def _phase_clock(self) -> Callable[[time | datetime], str | None]:
        # A room may use the same scene in two phases or override its schedule.
        # Evaluate the named phase independently of the baseline scene.
        plan = {start: phase for phase, start in self.phases.items()}
        fixed, calendar = self._calendar(plan)

        def phase_at(local: time | datetime) -> str | None:
            return scheduled_at(local, fixed, calendar)

        return phase_at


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


def _wall_time(value: object) -> time:
    if isinstance(value, time) and value.tzinfo is None:
        return value
    if isinstance(value, str):
        result = time.fromisoformat(value)
        if result.tzinfo is None:
            return result
    raise ValueError('Quote schedule times in YAML, for example "18:30", using local wall times')


def _sensor(device: Device, role: str) -> Sensor:
    return Sensor.model_validate({**device.model_dump(exclude={"ieee"}), "role": role})


def _solar_schedule(
    day: date, zone: str, location: Location, plan: dict[PhaseStart, str]
) -> Schedule:
    observer = Observer(location.latitude, location.longitude)
    result = {}
    for start, scene in plan.items():
        if isinstance(start, time):
            result[start] = scene
            continue
        event = sunrise if start == "sunrise" else sunset
        try:
            start_time = event(observer, date=day, tzinfo=ZoneInfo(zone)).time()
            result[start_time.replace(microsecond=0)] = scene
        except ValueError:
            # At polar latitudes some days have no sunrise or sunset.
            continue
    return tuple(sorted(result.items()))
