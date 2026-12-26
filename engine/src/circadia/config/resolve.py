from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from typing import Literal
from uuid import UUID
from zoneinfo import available_timezones

from circadia.config.behavior import AdaptiveRange, Behavior, HueVariant, Light, Rule
from circadia.config.documents import Document, read_document
from circadia.config.home import Home, HomeRoom, Sensor, light_scenes
from circadia.config.names import look_up
from circadia.config.problems import (
    ConfigError,
    Place,
    Problem,
    dotted,
    suggest,
    validate,
)
from circadia.config.sun import (
    EntryClock,
    Start,
    entry_clock,
    phase_clock,
    phase_starts,
    schedules,
    start_of,
    sun_times,
)
from circadia.config.types import is_clock
from circadia.domain import (
    HANDS_OFF,
    OFF,
    AdaptivePlan,
    Bounds,
    ClimatePlan,
    Daylight,
    Levels,
    ModeScene,
    Policy,
    RoomRules,
    Source,
    Transitions,
    WakeUp,
    WeatherSite,
    ZoneRule,
)
from circadia.heating import Policy as HeatingPolicy

_PROFILE_DELAYS = {
    "hallway": "30s",
    "living": "10m",
    "bedroom": "5m",
    "bathroom": "5m",
    "kitchen": "3m",
    "office": "15m",
}
_SKIP = "skip"
_RESERVED = {
    OFF: "keeps the lamps off",
    HANDS_OFF: "leaves the lamps alone",
    _SKIP: "drops an inherited entry",
}
_FAINT_BRIGHTNESS = 10
_COLDEST_MIRED = 1_000_000 / 6500
_WARMEST_MIRED = 1_000_000 / 2000


@dataclass(frozen=True, slots=True)
class Setting:
    brightness: float
    kelvin: int | None = None
    color: str | None = None


_LAMP_OFF = Setting(0)


@dataclass(frozen=True, slots=True)
class HueScene:
    id: UUID
    brightness_factor: float | None = None
    brightness: float | None = None
    dynamic: bool = False
    adaptive: bool = False
    lamps: Mapping[UUID, Setting] = field(default_factory=dict)

    @property
    def native(self) -> bool:
        return not self.lamps and self.brightness_factor is None and not self.adaptive


type Recipe = Mapping[UUID, Setting]
type _FadeClock = Callable[[time | datetime], float]


@dataclass(frozen=True, slots=True)
class Room:
    label: str
    settings: HomeRoom
    scenes: Mapping[str, Recipe | HueScene]
    policy: Policy


@dataclass(frozen=True, slots=True)
class Config:
    home: Home
    rooms: Mapping[str, Room]
    hints: tuple[Problem, ...] = field(compare=False, default=())
    heating: Mapping[str, HeatingPolicy] = field(default_factory=dict)

    @property
    def room_names(self) -> tuple[str, ...]:
        active = self.rooms.keys() | self.heating.keys()
        return tuple(name for name in self.home.rooms if name in active)

    @property
    def timezone(self) -> str:
        return self.home.timezone

    def settings_for(self, room: str) -> HomeRoom:
        return _inherited(self.home, room)

    def phase_starts(self, day: date) -> dict[str, time]:
        return phase_starts(self.home, day)

    def sun_times(self, day: date) -> dict[str, time]:
        return sun_times(self.home, day)

    def policies(self) -> dict[str, Policy]:
        return {name: room.policy for name, room in self.rooms.items()}

    def sensors_for(self, room: str) -> dict[str, Sensor]:
        return {
            sensor.zigbee: sensor
            for sensor in self.rooms[room].settings.sensors.values()
        }

    def lights_for(self, room: str) -> tuple[UUID, ...]:
        return tuple(lamp.hue for lamp in self.rooms[room].settings.lamps.values())

    def device_name(self, identifier: object) -> str:
        return self.home.ids.names().get(str(identifier), str(identifier))

    def lamp_names(self, room: str) -> dict[str, str]:
        return {
            str(lamp.hue): name
            for name, lamp in self.rooms[room].settings.lamps.items()
        }

    def phase_clock(self) -> EntryClock:
        return phase_clock(self.home)

    def same_as(self, other: Config) -> bool:
        return self.home == other.home


def load(path: Path) -> Config:
    return parse(read_text(path), path.name)


def read_text(path: Path) -> str:
    if path.is_dir():
        raise ValueError(f"{path} is a folder. Use the YAML file in it.")
    if not path.is_file():
        raise ValueError(f"There is no {path}. Run circadia init to create it.")
    return path.read_bytes().decode("utf-8")


def parse(text: str, file: str = "circadia.yml") -> Config:
    document = read_document(file, text)
    named, problems = look_up(document)
    home, layout = validate(Home, named)
    problems.extend(layout)
    if home is None:
        raise ConfigError(problems)
    resolver = _Resolver(home, _Mistakes(document, problems))
    return resolver.resolve()


class _Mistakes:
    def __init__(self, document: Document, problems: list[Problem]) -> None:
        self.document = document
        self.problems = problems

    def add(self, place: Place, message: str) -> None:
        already_reported = any(known.place == place for known in self.problems)
        if not already_reported:
            line = self.document.line(place)
            self.problems.append(Problem(self.document.file, line, place, message))


class _Resolver:
    def __init__(self, home: Home, mistakes: _Mistakes) -> None:
        self._home = home
        self._mistakes = mistakes
        self._hints = _Mistakes(mistakes.document, [])
        self._phase_at = phase_clock(home)

    def resolve(self) -> Config:
        self._check_equipment()
        self._check_schedules()
        self._check_sonos()
        for name, light in self._home.scenes.items():
            self._check_scene_name(("scenes", name))
            self._check_light(("scenes", name), light)
        rooms = {}
        heating = {}
        for name, original in self._home.rooms.items():
            settings = _inherited(self._home, name)
            self._check_climate(name, settings)
            if original.heating is not None or original.thermostats:
                policy = self._heating(("rooms", name), settings)
                if policy is not None:
                    heating[name] = policy
                if not settings.lamps and not settings.sensors:
                    continue
            room = self._room(name, settings)
            if room is not None:
                rooms[name] = room
        if not rooms and not heating and not self._mistakes.problems:
            self._mistakes.add(
                ("rooms",), "No room has both a lamp and a motion or presence sensor."
            )
        if self._mistakes.problems:
            raise ConfigError(self._mistakes.problems)
        hints = sorted(self._hints.problems, key=lambda hint: hint.line)
        return Config(self._home, rooms, tuple(hints), heating)

    def _check_sonos(self) -> None:
        settings = self._home.sonos
        if settings is None:
            return
        if settings.pause_on_leave and not self._home.presence.devices:
            self._mistakes.add(
                ("sonos",), "List the FRITZ!Box phone names in presence.devices."
            )
        for room in settings.rooms:
            if room not in self._home.rooms:
                self._mistakes.add(
                    ("sonos", "rooms", room), "Choose a configured Circadia room."
                )

    def _check_climate(self, name: str, room: HomeRoom) -> None:
        place = ("rooms", name)
        sensors = [s for s in room.sensors.values() if s.detects == "climate"]
        active = room.thermostats or self._home.rooms[name].heating is not None
        external = active and room.heating and room.heating.use_room_temperature
        if len(sensors) > 1:
            self._mistakes.add(
                (*place, "sensors"), "Choose one climate sensor per room."
            )
        if not sensors and (room.ventilation or external):
            self._mistakes.add(
                (*place, "sensors"), "Add a sensor with detects: climate."
            )
        if room.ventilation is None:
            return
        if self._home.location is None:
            self._mistakes.add((*place, "ventilation"), "Open-Meteo needs a location.")
        if not room.lamps or not any(s.activity for s in room.sensors.values()):
            self._mistakes.add(
                (*place, "ventilation"),
                "The signal needs a lamp and a motion or presence sensor.",
            )

    def _check_equipment(self) -> None:
        owners: dict[object, str] = {}
        for name, room in self._home.rooms.items():
            place = ("rooms", name)
            for alias, thermostat in room.thermostats.items():
                self._claim(owners, thermostat.zigbee, (*place, "thermostats", alias))
            for alias, lamp in room.lamps.items():
                self._claim(owners, lamp.hue, (*place, "lamps", alias))
                self._check_spot(room, (*place, "lamps", alias, "spot"), lamp.spot)
            for alias, sensor in room.sensors.items():
                self._claim(owners, sensor.zigbee, (*place, "sensors", alias))
                self._check_spot(room, (*place, "sensors", alias, "spot"), sensor.spot)
            if room.hue_room is not None:
                self._claim(owners, room.hue_room, (*place, "hue_room"))
            source = room.daylight_from
            if source is not None and source not in room.sensors:
                message = f'There is no sensor "{source}" in this room.'
                self._mistakes.add(
                    (*place, "daylight_from"), suggest(message, source, room.sensors)
                )
            dedicated = _daylight_sensors(room)
            if source is None and len(dedicated) > 1:
                names = ", ".join(dedicated)
                self._mistakes.add(
                    (*place, "sensors"),
                    "Several sensors detect daylight. Name one of them in "
                    f"daylight_from: {names}.",
                )

    def _claim(self, owners: dict[object, str], device: object, place: Place) -> None:
        owner = owners.setdefault(device, dotted(place))
        if owner != dotted(place):
            self._mistakes.add(place, f"{owner} already uses this device.")

    def _check_spot(self, room: HomeRoom, place: Place, spot: str | None) -> None:
        if spot is not None and spot not in room.spots:
            message = f'"{spot}" is missing in the spots of this room.'
            self._mistakes.add(place, suggest(message, spot, room.spots))

    def _check_schedules(self) -> None:
        home = self._home
        if home.timezone not in available_timezones():
            message = f'There is no timezone "{home.timezone}".'
            self._mistakes.add(
                ("timezone",), suggest(message, home.timezone, available_timezones())
            )
        starts: dict[str, str] = {}
        for phase, settings in home.phases.items():
            start = settings.at
            if starts.setdefault(start, phase) != phase:
                self._mistakes.add(
                    ("phases", phase), f"{starts[start]} starts at the same time."
                )
            if not is_clock(start) and home.location is None:
                self._mistakes.add(
                    ("phases", phase),
                    f"{start} needs a location, for example "
                    "location: {latitude: 52.52, longitude: 13.405}.",
                )

    def _heating(self, place: Place, room: HomeRoom) -> HeatingPolicy | None:
        plan = room.heating
        starts: dict[Start, float] = {}
        phases = self._home.phases
        if plan is not None:
            for key, value in plan.schedule.items():
                where = self._origin(place, "heating", "schedule", key)
                if not is_clock(key) and key not in phases:
                    self._mistakes.add(
                        where, suggest(f'Unknown phase "{key}".', key, phases)
                    )
                    continue
                if value == _SKIP:
                    continue
                raw = phases[key].at if key in phases else key
                start = start_of(raw)
                if start in starts:
                    self._mistakes.add(where, f"Another heating entry starts at {raw}.")
                starts[start] = value
        fixed, calendar = schedules(starts, self._home)
        if plan is None or not fixed:
            self._mistakes.add(
                (*place, "heating", "schedule"),
                "Heating needs at least one fixed start time.",
            )
            return None
        return HeatingPolicy(
            thermostats=frozenset(item.zigbee for item in room.thermostats.values()),
            schedule=fixed,
            calendar=calendar,
            away_temperature=plan.away,
            away_after_seconds=self._home.presence.away_after,
            manual_seconds=plan.manual_override,
            lower_early_seconds=plan.lower_early,
            window_detection=plan.window_detection,
            room_sensor=room.climate_sensor if plan.use_room_temperature else None,
        )

    def _room(self, name: str, room: HomeRoom) -> Room | None:
        place = ("rooms", name)
        self._check_phase_lights(place, self._home.rooms[name])
        scenes = self._scenes(place, room)
        missing = None
        if not room.lamps:
            missing = "lamps"
        elif not any(sensor.activity for sensor in room.sensors.values()):
            missing = "motion or presence sensor"
        if missing is not None:
            message = f"Circadia leaves this room alone. It has no {missing}."
            if room.thermostats or self._home.rooms[name].heating is not None:
                message = f"Heating only. This room has no {missing}."
            self._hints.add(place, message)
            return None
        for scene, lights in room.scenes.items():
            if isinstance(lights, HueVariant):
                continue
            off = [lamp for lamp in room.lamps if lamp not in lights]
            if off and scene in (*room.schedule.values(), *room.modes.values()):
                message = (
                    f"Lamps that a scene does not name stay off, here {', '.join(off)}."
                )
                self._hints.add((*place, "scenes", scene), message)
        policy = self._policy(place, room, scenes)
        if policy is None:
            return None
        return Room(room.name or name, room, scenes, policy)

    def _check_phase_lights(self, place: Place, room: HomeRoom) -> None:
        for phase, light in room.light.items():
            where = (*place, "light", phase)
            if phase not in self._home.phases:
                message = f'There is no phase "{phase}".'
                self._mistakes.add(where, suggest(message, phase, self._home.phases))
            if phase in room.schedule:
                self._mistakes.add(
                    (*place, "schedule", phase),
                    f"light already sets {phase}. Remove one of them.",
                )
            if isinstance(light, HueVariant):
                continue
            self._check_light(where, light)
            for alias, own_light in light.lamps.items():
                lamp = room.lamps.get(alias)
                if lamp is None:
                    message = f'There is no lamp "{alias}" in this room.'
                    self._mistakes.add(
                        (*where, "lamps", alias), suggest(message, alias, room.lamps)
                    )
                else:
                    fixed = lamp.tone == "fixed"
                    self._check_light((*where, "lamps", alias), own_light, fixed=fixed)

    def _scenes(self, place: Place, room: HomeRoom) -> dict[str, Recipe | HueScene]:
        scenes: dict[str, Recipe | HueScene] = {
            OFF: {lamp.hue: _LAMP_OFF for lamp in room.lamps.values()}
        }
        for name, light in self._home.scenes.items():
            scenes[name] = {
                lamp.hue: _setting(light, fixed=lamp.tone == "fixed")
                for lamp in room.lamps.values()
            }
        for name, light in light_scenes(room).items():
            if isinstance(light, HueVariant):
                where = (*place, "light", name.removeprefix("light."))
                scenes[name] = self._variant(where, room, light)
                continue
            scenes[name] = {
                lamp.hue: _setting(
                    light.lamps.get(alias, light), fixed=lamp.tone == "fixed"
                )
                for alias, lamp in room.lamps.items()
            }
        for name, lights in room.scenes.items():
            where = (*place, "scenes", name)
            self._check_scene_name(where)
            if name in self._home.scenes:
                self._mistakes.add(where, f"{name} is already a scene for all rooms.")
            if isinstance(lights, HueVariant):
                scenes[name] = self._variant(where, room, lights)
                continue
            recipe = {lamp.hue: _LAMP_OFF for lamp in room.lamps.values()}
            recipe.update(self._lamp_settings(where, room, lights))
            scenes[name] = recipe
        for name, identifier in room.hue_scenes.items():
            if name in scenes or name in _RESERVED:
                self._mistakes.add(
                    (*place, "hue_scenes", name),
                    f"There already is a scene {name}. Choose another name.",
                )
            scenes[name] = HueScene(identifier)
        return scenes

    def _variant(
        self, where: Place, room: HomeRoom, variant: HueVariant
    ) -> HueScene | Recipe:
        identifier = room.hue_scenes.get(variant.base)
        if identifier is None:
            message = f'There is no Hue scene "{variant.base}" in this room.'
            self._mistakes.add(
                (*where, "base"), suggest(message, variant.base, room.hue_scenes)
            )
            return {}
        if variant.adaptive and room.adaptive is None:
            self._mistakes.add(
                (*where, "adaptive"), "Configure adaptive light in this room first."
            )
        lamps = self._lamp_settings((*where, "lamps"), room, variant.lamps)
        return HueScene(
            identifier,
            brightness_factor=variant.brightness_factor,
            brightness=variant.brightness,
            dynamic=variant.dynamic,
            adaptive=variant.adaptive,
            lamps=lamps,
        )

    def _lamp_settings(
        self, where: Place, room: HomeRoom, lights: Mapping[str, Light | Literal["off"]]
    ) -> dict[UUID, Setting]:
        lamps = {}
        for alias, light in lights.items():
            lamp = room.lamps.get(alias)
            entry = (*where, alias)
            if lamp is None:
                message = f'There is no lamp "{alias}" in this room.'
                self._mistakes.add(entry, suggest(message, alias, room.lamps))
            elif light == "off":
                lamps[lamp.hue] = _LAMP_OFF
            else:
                fixed = lamp.tone == "fixed"
                self._check_light(entry, light, fixed=fixed)
                lamps[lamp.hue] = _setting(light, fixed=fixed)
        return lamps

    def _check_scene_name(self, place: Place) -> None:
        name = str(place[-1])
        if name in _RESERVED:
            self._mistakes.add(
                place,
                f"{name} is reserved. In a schedule it {_RESERVED[name]}. Choose "
                "another name.",
            )

    def _check_light(self, place: Place, light: Light, *, fixed: bool = False) -> None:
        if light.brightness == 0:
            return
        tone = light.warmth is not None or light.color is not None
        if not fixed and not tone:
            self._mistakes.add(
                place, "Add warmth from 0 (cold) to 100 (candlelight), or a color."
            )
        if fixed and tone:
            self._hints.add(
                place, f"{place[-1]} has a fixed tone. Only its brightness counts."
            )

    def _policy(
        self, place: Place, room: HomeRoom, scenes: Mapping[str, Recipe | HueScene]
    ) -> Policy | None:
        starts = self._starts(place, room, scenes)
        self._check_modes(place, room, scenes)
        rules = tuple(self._rules(place, room, scenes))
        adaptive = self._adaptive(place, room, scenes)
        wake_up = self._wake_up(place, room, scenes)
        if self._mistakes.problems:
            return None
        fixed, calendar = schedules(starts, self._home)
        sensors = room.sensors.values()
        contexts = sorted(
            room.contexts.items(), key=lambda pair: (-pair[1].priority, pair[0])
        )
        source = _light_level_sensor(room)
        modes = tuple(ModeScene(mode, scene) for mode, scene in room.modes.items())
        manual_seconds = room.manual_override
        if manual_seconds == "until_empty":
            manual_seconds = None
        phase_at = None
        if self._uses_phases(rules, adaptive, wake_up):
            phase_at = self._phase_at
        return Policy(
            lights=tuple(str(lamp.hue) for lamp in room.lamps.values()),
            sensors=frozenset(item.zigbee for item in sensors if item.activity),
            presence=frozenset(
                item.zigbee for item in sensors if item.detects == "presence"
            ),
            vacancy_timeout_seconds=room.turn_off_after,
            scene_pause_seconds=room.pause_for,
            daylight=room.dark_below_lux if room.turn_on_when == "dark" else None,
            ambient=Daylight(source, room.max_age, room.hysteresis_lux),
            schedule=fixed,
            calendar=calendar,
            modes=modes,
            manual_seconds=manual_seconds,
            transitions=Transitions(
                room.transitions.enter,
                room.transitions.leave,
                room.transitions.phase_change,
                room.transitions.warn,
                frozenset(name for name, recipe in scenes.items() if _is_faint(recipe)),
                self._fade_clock(room),
            ),
            rules=RoomRules(
                climate=_climate_plan(room, self._home),
                zones=rules,
                sources=tuple(
                    Source(name, tuple(item.states.items()), item.debounce, item.ttl)
                    for name, item in contexts
                ),
                adaptive=adaptive,
                phase_at=phase_at,
                wake_up=wake_up,
            ),
        )

    def _uses_phases(
        self,
        rules: tuple[ZoneRule, ...],
        adaptive: AdaptivePlan | None,
        wake_up: WakeUp | None,
    ) -> bool:
        return bool(self._home.phases) and bool(rules or adaptive or wake_up)

    def _check_modes(
        self, place: Place, room: HomeRoom, scenes: Mapping[str, object]
    ) -> None:
        for mode, scene in room.modes.items():
            self._check_scene(
                self._origin(place, "modes", mode), scene, scenes, reserved={HANDS_OFF}
            )
        for name, context in room.contexts.items():
            for state, mode in context.states.items():
                if mode is not None and mode not in room.modes:
                    where = self._origin(place, "contexts", name, "states", state)
                    message = f'There is no mode "{mode}" in this room.'
                    self._mistakes.add(where, suggest(message, mode, room.modes))

    def _starts(
        self, place: Place, room: HomeRoom, scenes: Mapping[str, object]
    ) -> dict[Start, str]:
        phases = self._home.phases
        starts: dict[Start, str] = {}
        clear = True
        for key, scene in room.schedule.items():
            where = self._origin(place, "schedule", key)
            if not is_clock(key) and key not in phases:
                message = f'"{key}" is neither a phase nor a time such as 22:00.'
                self._mistakes.add(where, suggest(message, key, phases))
                clear = False
                continue
            self._check_scene(where, scene, scenes, reserved={HANDS_OFF, _SKIP})
            if scene == _SKIP:
                continue
            written_start = phases[key].at if key in phases else key
            start = start_of(written_start)
            if start in starts:
                self._mistakes.add(
                    where, f"Another entry also starts at {written_start}."
                )
            starts[start] = scene
        written = self._mistakes.document.lines
        for phase in phases.keys() - room.schedule.keys():
            if clear and ("defaults", "schedule", phase) not in written:
                self._mistakes.add(
                    (*place, "schedule", phase),
                    f"There is no scene for the phase {phase}. Add it to "
                    "defaults.schedule or to this room. skip makes the room ignore it.",
                )
        if clear and not any(isinstance(start, time) for start in starts):
            message = "The schedule is empty. Add entries such as 22:00: reading."
            if starts:
                message = (
                    "The schedule needs an entry with a fixed time. Not every day has "
                    "a sunrise or sunset everywhere."
                )
            self._mistakes.add((*place, "schedule"), message)
        return starts

    def _fade_clock(self, room: HomeRoom) -> _FadeClock | None:
        phases = self._home.phases
        fades = {
            name: phase.fade for name, phase in phases.items() if phase.fade is not None
        }
        if not fades:
            return None
        entries: dict[Start, str] = {}
        for key, scene in room.schedule.items():
            if scene != _SKIP:
                entries[start_of(phases[key].at if key in phases else key)] = key
        entry_at = entry_clock(entries, self._home)

        def fade_at(local: time | datetime) -> float:
            return fades.get(entry_at(local) or "", room.transitions.phase_change)

        return fade_at

    def _rules(
        self, place: Place, room: HomeRoom, scenes: Mapping[str, Recipe | HueScene]
    ) -> Iterable[ZoneRule]:
        previous: list[ZoneRule] = []
        for index, rule in enumerate(room.rules):
            where = (*place, "rules", index)
            if rule.at not in room.spots:
                message = f'There is no spot "{rule.at}" in this room.'
                if not room.spots:
                    message = f"{message} Add spots: [{rule.at}] to it."
                self._mistakes.add(
                    (*where, "at"), suggest(message, rule.at, room.spots)
                )
                continue
            for position, phase in enumerate(rule.phases):
                if phase not in self._home.phases:
                    message = f'There is no phase "{phase}".'
                    self._mistakes.add(
                        (*where, "phases", position),
                        suggest(message, phase, self._home.phases),
                    )
            sensors = frozenset(
                sensor.zigbee
                for sensor in room.sensors.values()
                if sensor.spot == rule.at and sensor.activity
            )
            if not sensors:
                self._mistakes.add(
                    (*where, "at"),
                    f"No motion or presence sensor watches {rule.at}. "
                    f"Add spot: {rule.at} to one of them.",
                )
            if isinstance(scenes.get(rule.scene), HueScene):
                self._mistakes.add(
                    (*where, "scene"),
                    "A rule cannot use a Hue scene. Name the lamps in a scene of this "
                    "room.",
                )
                continue
            self._check_scene((*where, "scene"), rule.scene, scenes, reserved=set())
            compiled = ZoneRule(
                name=f"{rule.at}.{rule.scene}",
                sensors=sensors,
                lights=tuple(map(str, self._rule_lamps(where, room, rule))),
                scene=rule.scene,
                dwell_seconds=rule.after,
                phases=frozenset(rule.phases),
            )
            if any(earlier.covers(compiled) for earlier in previous):
                self._hints.add(where, "An earlier rule always wins over this one.")
            previous.append(compiled)
        return previous

    def _check_scene(
        self,
        place: Place,
        scene: str,
        scenes: Mapping[str, object],
        *,
        reserved: set[str],
    ) -> None:
        if scene in scenes or scene in reserved:
            return
        if scene in _RESERVED:
            self._mistakes.add(place, f"{scene} only works in a schedule.")
            return
        message = f'There is no scene "{scene}".'
        self._mistakes.add(place, suggest(message, scene, {*scenes, *reserved}))

    def _adaptive(
        self, place: Place, room: HomeRoom, scenes: Mapping[str, Recipe | HueScene]
    ) -> AdaptivePlan | None:
        plan = room.adaptive
        if plan is None:
            return None
        where = self._origin(place, "adaptive")
        source = room.sensors.get(room.daylight_from or "") or next(
            iter(_daylight_sensors(room).values()), None
        )
        if source is None or source.detects != "daylight":
            self._mistakes.add(
                where,
                f"Adaptive light needs a sensor in {place[-1]} that cannot see the "
                "lamps, with detects: daylight.",
            )
        target = room.bright_above_lux
        if target is None or target <= room.adaptive_step_lux:
            self._mistakes.add(
                where,
                f"Adaptive light needs bright_above_lux in {place[-1]}, above "
                "adaptive_step_lux.",
            )
            return None
        for phase in plan.phases.keys() - self._home.phases.keys():
            message = f'There is no phase "{phase}".'
            self._mistakes.add(
                self._origin(place, "adaptive", "phases", phase),
                suggest(message, phase, self._home.phases),
            )
        return AdaptivePlan(
            target_lux=target,
            bounds=_bounds(plan),
            phases=tuple(
                (phase, _bounds(value)) for phase, value in plan.phases.items()
            ),
            interval_seconds=plan.interval,
            hysteresis_lux=room.adaptive_step_lux,
            exempt_scenes=frozenset(
                name
                for name, scene in scenes.items()
                if isinstance(scene, HueScene) and not scene.adaptive
            )
            | {OFF, HANDS_OFF},
        )

    def _wake_up(
        self, place: Place, room: HomeRoom, scenes: Mapping[str, Recipe | HueScene]
    ) -> WakeUp | None:
        plan = room.wake_up
        if plan is None:
            return None
        phases = self._home.phases
        if plan.after not in phases:
            message = f'There is no phase "{plan.after}".'
            self._mistakes.add(
                self._origin(place, "wake_up", "after"),
                suggest(message, plan.after, phases),
            )
        if room.adaptive is not None:
            self._mistakes.add(
                self._origin(place, "wake_up"),
                "Adaptive light already sets the brightness. Use either wake_up or "
                "adaptive.",
            )
        levels = {name: _shared_white_light(recipe) for name, recipe in scenes.items()}
        scene = room.schedule.get(plan.after)
        if scene in levels and levels[scene] is None:
            self._hints.add(
                self._origin(place, "wake_up"),
                f"{scene} keeps its light. Only scenes with one white light for all "
                "lamps brighten slowly.",
            )
        return WakeUp(
            plan.after,
            plan.over,
            tuple((name, value) for name, value in levels.items() if value is not None),
        )

    def _origin(self, place: Place, *keys: str) -> Place:
        in_room = (*place, *keys)
        return (
            in_room if in_room in self._mistakes.document.lines else ("defaults", *keys)
        )

    def _rule_lamps(self, where: Place, room: HomeRoom, rule: Rule) -> tuple[UUID, ...]:
        room_scene = room.scenes.get(rule.scene)
        if isinstance(room_scene, dict):
            return tuple(
                room.lamps[alias].hue for alias in room_scene if alias in room.lamps
            )
        lamps_at_spot = tuple(
            lamp.hue for lamp in room.lamps.values() if lamp.spot == rule.at
        )
        if not lamps_at_spot:
            self._mistakes.add(
                (*where, "scene"),
                f"No lamp stands at {rule.at}. Add spot: {rule.at} to one of them, or "
                "name the lamps in a scene of this room.",
            )
        return lamps_at_spot


def _climate_plan(room: HomeRoom, home: Home) -> ClimatePlan | None:
    sensor = room.climate_sensor
    if sensor is None:
        return None
    rule, site = room.ventilation, home.location
    if rule is None or site is None:
        return ClimatePlan(sensor)
    return ClimatePlan(
        sensor,
        location=WeatherSite(site.latitude, site.longitude),
        above=rule.humidity_above,
        below=rule.humidity_below,
        after=rule.after,
        remind_after=rule.remind_after,
        margin=rule.min_difference,
    )


def _daylight_sensors(room: HomeRoom) -> dict[str, Sensor]:
    return {
        name: item for name, item in room.sensors.items() if item.detects == "daylight"
    }


def _is_faint(recipe: Recipe | HueScene) -> bool:
    if isinstance(recipe, HueScene):
        limit = recipe.brightness
        if recipe.brightness_factor is not None:
            limit = recipe.brightness_factor * 100
        if limit is None or limit > _FAINT_BRIGHTNESS:
            return False
        recipe = recipe.lamps
    return all(setting.brightness <= _FAINT_BRIGHTNESS for setting in recipe.values())


def _shared_white_light(recipe: Recipe | HueScene) -> Levels | None:
    if isinstance(recipe, HueScene):
        return None
    lit = [setting for setting in recipe.values() if setting.brightness > 0]
    tones = {(setting.brightness, setting.kelvin, setting.color) for setting in lit}
    if len(tones) != 1:
        return None
    brightness, kelvin, color = tones.pop()
    return None if kelvin is None or color is not None else Levels(brightness, kelvin)


def _light_level_sensor(room: HomeRoom) -> str | None:
    if room.daylight_from is not None:
        return room.sensors[room.daylight_from].zigbee
    return next((sensor.zigbee for sensor in _daylight_sensors(room).values()), None)


def _bounds(limits: AdaptiveRange) -> Bounds:
    dark, bright = (
        _setting(limits.dark, fixed=False),
        _setting(limits.bright, fixed=False),
    )
    assert dark.kelvin is not None and bright.kelvin is not None
    return Bounds(
        dark=Levels(dark.brightness, dark.kelvin),
        bright=Levels(bright.brightness, bright.kelvin),
    )


def _setting(light: Light, *, fixed: bool) -> Setting:
    if light.brightness == 0:
        return _LAMP_OFF
    if fixed:
        return Setting(light.brightness)
    kelvin = None if light.warmth is None else _kelvin(light.warmth)
    return Setting(light.brightness, kelvin, light.color)


def _kelvin(warmth: float) -> int:
    mired = _COLDEST_MIRED + (_WARMEST_MIRED - _COLDEST_MIRED) * warmth / 100
    return round(1_000_000 / mired)


def _inherited(home: Home, name: str) -> HomeRoom:
    own = home.rooms[name]
    defaults = home.defaults
    if own.profile:
        profile = Behavior.model_validate(
            {"turn_off_after": _PROFILE_DELAYS[own.profile]}
        )
        defaults = profile.inherit(defaults)
    return own.inherit(defaults).with_scheduled_light(home.phases)
