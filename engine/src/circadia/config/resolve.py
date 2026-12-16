"""Check a home as a whole and turn it into one policy per room."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time
from functools import lru_cache
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo, available_timezones

from astral import Observer
from astral.sun import sunrise, sunset

from circadia.config.behavior import AdaptiveRange, Light, Rule
from circadia.config.documents import Document, read_document
from circadia.config.home import Home, HomeRoom, Location, Sensor
from circadia.config.names import look_up
from circadia.config.problems import ConfigError, Place, Problem, dotted, suggest, validate
from circadia.config.types import is_clock
from circadia.domain import (
    HANDS_OFF,
    OFF,
    AdaptivePlan,
    Bounds,
    Daylight,
    Levels,
    Policy,
    RoomRules,
    Schedule,
    Source,
    Transitions,
    WakeUp,
    ZoneRule,
    scheduled_at,
)

_SKIP = "skip"
_RESERVED = {
    OFF: "keeps the lamps off",
    HANDS_OFF: "leaves the lamps alone",
    _SKIP: "drops an inherited entry",
}
_FAINT_BRIGHTNESS = 10
_COLDEST_MIRED = 1_000_000 / 6500
_WARMEST_MIRED = 1_000_000 / 2000


@dataclass(frozen=True)
class Setting:
    """The light of one lamp. A brightness of 0 is off."""

    brightness: float
    kelvin: int | None = None
    color: str | None = None


@dataclass(frozen=True)
class HueScene:
    id: UUID


type Recipe = Mapping[UUID, Setting]
type _Start = time | str
type PhaseClock = Callable[[time | datetime], str | None]


@dataclass(frozen=True)
class Room:
    """One room that Circadia automates, with everything it inherits from the defaults."""

    label: str
    settings: HomeRoom
    scenes: Mapping[str, Recipe | HueScene]
    policy: Policy


@dataclass(frozen=True)
class Config:
    home: Home
    rooms: Mapping[str, Room]
    hints: tuple[Problem, ...] = field(compare=False, default=())

    @property
    def timezone(self) -> str:
        return self.home.timezone

    def policies(self) -> dict[str, Policy]:
        return {name: room.policy for name, room in self.rooms.items()}

    def sensors_for(self, room: str) -> dict[str, Sensor]:
        """The sensors of a room by IEEE address."""
        return {sensor.zigbee: sensor for sensor in self.rooms[room].settings.sensors.values()}

    def lights_for(self, room: str) -> tuple[UUID, ...]:
        return tuple(lamp.hue for lamp in self.rooms[room].settings.lamps.values())

    def lamp_names(self, room: str) -> dict[str, str]:
        return {str(lamp.hue): name for name, lamp in self.rooms[room].settings.lamps.items()}

    def phase_clock(self) -> PhaseClock:
        """Resolve the phase that all rooms share, whatever scenes they choose for it."""
        return _phase_clock(self.home)

    def same_as(self, other: "Config") -> bool:
        """Compare the content, not the comments or the layout."""
        return self.home == other.home


class _Mistakes:
    """Collect problems. A broken entry is only reported once."""

    def __init__(self, document: Document, problems: list[Problem]) -> None:
        self.document = document
        self.problems = problems

    def add(self, place: Place, message: str) -> None:
        if all(known.place != place for known in self.problems):
            line = self.document.line(place)
            self.problems.append(Problem(self.document.file, line, place, message))


def load(path: Path) -> Config:
    return parse(read_text(path), path.name)


def read_text(path: Path) -> str:
    """Read the file without changing its line endings, so that it can be written back."""
    if path.is_dir():
        raise ValueError(f"{path} is a folder. Use the YAML file in it.")
    if not path.is_file():
        raise ValueError(f"There is no {path}. Run circadia init to create it.")
    return path.read_bytes().decode("utf-8")


def parse(text: str, file: str = "circadia.yaml") -> Config:
    document = read_document(file, text)
    named, problems = look_up(document)
    home, layout = validate(Home, named)
    problems.extend(layout)
    if home is None:
        raise ConfigError(problems)
    resolver = _Resolver(home, _Mistakes(document, problems))
    return resolver.resolve()


class _Resolver:
    def __init__(self, home: Home, mistakes: _Mistakes) -> None:
        self._home = home
        self._mistakes = mistakes
        self._hints = _Mistakes(mistakes.document, [])
        self._phase_at = _phase_clock(home)

    def resolve(self) -> Config:
        self._check_equipment()
        self._check_calendar()
        for name, light in self._home.scenes.items():
            self._check_scene_name(("scenes", name))
            self._check_light(("scenes", name), light)
        rooms = {}
        for name in self._home.rooms:
            room = self._room(name)
            if room is not None:
                rooms[name] = room
        if not rooms and not self._mistakes.problems:
            self._mistakes.add(
                ("rooms",), "No room has both a lamp and a motion or presence sensor."
            )
        if self._mistakes.problems:
            raise ConfigError(self._mistakes.problems)
        hints = sorted(self._hints.problems, key=lambda hint: hint.line)
        return Config(self._home, rooms, tuple(hints))

    def _check_equipment(self) -> None:
        owners: dict[object, str] = {}
        for name, room in self._home.rooms.items():
            place = ("rooms", name)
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
                    f"Several sensors detect daylight. Name one of them in daylight_from: {names}.",
                )

    def _claim(self, owners: dict[object, str], device: object, place: Place) -> None:
        owner = owners.setdefault(device, dotted(place))
        if owner != dotted(place):
            self._mistakes.add(place, f"{owner} already uses this device.")

    def _check_spot(self, room: HomeRoom, place: Place, spot: str | None) -> None:
        if spot is not None and spot not in room.spots:
            message = f'"{spot}" is missing in the spots of this room.'
            self._mistakes.add(place, suggest(message, spot, room.spots))

    def _check_calendar(self) -> None:
        home = self._home
        if home.timezone not in available_timezones():
            message = f'There is no timezone "{home.timezone}".'
            self._mistakes.add(
                ("timezone",), suggest(message, home.timezone, available_timezones())
            )
        starts: dict[str, str] = {}
        for phase, start in home.phases.items():
            if starts.setdefault(start, phase) != phase:
                self._mistakes.add(("phases", phase), f"{starts[start]} starts at the same time.")
            if not is_clock(start) and home.location is None:
                self._mistakes.add(
                    ("phases", phase),
                    f"{start} needs a location, for example "
                    "location: {latitude: 52.52, longitude: 13.405}.",
                )

    def _check_scene_name(self, place: Place) -> None:
        name = str(place[-1])
        if name in _RESERVED:
            self._mistakes.add(
                place,
                f"{name} is reserved. In a schedule it {_RESERVED[name]}. Choose another name.",
            )

    def _check_light(self, place: Place, light: Light, *, fixed: bool = False) -> None:
        if light.brightness == 0:
            return
        tone = light.warmth is not None or light.color is not None
        if not fixed and not tone:
            self._mistakes.add(place, "Add warmth from 0 (cold) to 100 (candlelight), or a color.")
        if fixed and tone:
            self._hints.add(place, f"{place[-1]} has a fixed tone. Only its brightness counts.")

    def _room(self, name: str) -> Room | None:
        place = ("rooms", name)
        room = self._home.rooms[name].inherit(self._home.defaults)
        scenes = self._scenes(place, room)
        missing = None
        if not room.lamps:
            missing = "lamps"
        elif all(sensor.detects == "daylight" for sensor in room.sensors.values()):
            missing = "motion or presence sensor"
        if missing is not None:
            self._hints.add(place, f"Circadia leaves this room alone. It has no {missing}.")
            return None
        for scene, lights in room.scenes.items():
            off = [lamp for lamp in room.lamps if lamp not in lights]
            if off and scene in (*room.schedule.values(), *room.modes.values()):
                message = f"Lamps that a scene does not name stay off, here {', '.join(off)}."
                self._hints.add((*place, "scenes", scene), message)
        policy = self._policy(place, room, scenes)
        if policy is None:
            return None
        return Room(room.name or name, room, scenes, policy)

    def _scenes(self, place: Place, room: HomeRoom) -> dict[str, Recipe | HueScene]:
        scenes: dict[str, Recipe | HueScene] = {
            OFF: {lamp.hue: Setting(0) for lamp in room.lamps.values()}
        }
        for name, light in self._home.scenes.items():
            scenes[name] = {
                lamp.hue: _setting(light, fixed=lamp.tone == "fixed")
                for lamp in room.lamps.values()
            }
        for name, lights in room.scenes.items():
            where = (*place, "scenes", name)
            self._check_scene_name(where)
            if name in self._home.scenes:
                self._mistakes.add(where, f"{name} is already a scene for all rooms.")
            recipe = {lamp.hue: Setting(0) for lamp in room.lamps.values()}
            for alias, light in lights.items():
                lamp = room.lamps.get(alias)
                if lamp is None:
                    message = f'There is no lamp "{alias}" in this room.'
                    self._mistakes.add((*where, alias), suggest(message, alias, room.lamps))
                    continue
                fixed = lamp.tone == "fixed"
                self._check_light((*where, alias), light, fixed=fixed)
                recipe[lamp.hue] = _setting(light, fixed=fixed)
            scenes[name] = recipe
        for name, identifier in room.hue_scenes.items():
            if name in scenes or name in _RESERVED:
                self._mistakes.add(
                    (*place, "hue_scenes", name),
                    f"There already is a scene {name}. Choose another name.",
                )
            scenes[name] = HueScene(identifier)
        return scenes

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
        fixed, calendar = _calendar(starts, self._home)
        sensors = room.sensors.values()
        contexts = sorted(room.contexts.items(), key=lambda pair: (-pair[1].priority, pair[0]))
        source = _daylight_source(room)
        return Policy(
            lights=tuple(str(lamp.hue) for lamp in room.lamps.values()),
            sensors=frozenset(item.zigbee for item in sensors if item.detects != "daylight"),
            presence=frozenset(item.zigbee for item in sensors if item.detects == "presence"),
            vacancy_timeout_seconds=room.turn_off_after,
            scene_pause_seconds=room.pause_for,
            daylight=room.dark_below_lux if room.turn_on_when == "dark" else None,
            ambient=Daylight(source, room.max_age, room.hysteresis_lux),
            schedule=fixed,
            calendar=calendar,
            modes=tuple(room.modes.items()),
            manual_seconds=None if room.manual_override == "until_empty" else room.manual_override,
            transitions=Transitions(
                room.transitions.enter,
                room.transitions.leave,
                room.transitions.phase_change,
                room.transitions.warn,
                frozenset(name for name, recipe in scenes.items() if _is_faint(recipe)),
            ),
            rules=RoomRules(
                zones=rules,
                sources=tuple(
                    Source(name, tuple(item.states.items()), item.debounce, item.ttl)
                    for name, item in contexts
                ),
                adaptive=adaptive,
                phase_at=self._phase_at if self._uses_phases(rules, adaptive, wake_up) else None,
                wake_up=wake_up,
            ),
        )

    def _uses_phases(
        self, rules: tuple[ZoneRule, ...], adaptive: AdaptivePlan | None, wake_up: WakeUp | None
    ) -> bool:
        return bool(self._home.phases) and bool(rules or adaptive or wake_up)

    def _check_modes(self, place: Place, room: HomeRoom, scenes: Mapping[str, object]) -> None:
        for mode, scene in room.modes.items():
            self._check_scene(self._origin(place, "modes", mode), scene, scenes, {HANDS_OFF})
        for name, context in room.contexts.items():
            for state, mode in context.states.items():
                if mode is not None and mode not in room.modes:
                    where = self._origin(place, "contexts", name, "states", state)
                    message = f'There is no mode "{mode}" in this room.'
                    self._mistakes.add(where, suggest(message, mode, room.modes))

    def _starts(
        self, place: Place, room: HomeRoom, scenes: Mapping[str, object]
    ) -> dict[_Start, str]:
        """Check the schedule of a room and look up when each entry starts."""
        phases = self._home.phases
        starts: dict[_Start, str] = {}
        clear = True
        for key, scene in room.schedule.items():
            where = self._origin(place, "schedule", key)
            if not is_clock(key) and key not in phases:
                message = f'"{key}" is neither a phase nor a time such as 22:00.'
                self._mistakes.add(where, suggest(message, key, phases))
                clear = False
                continue
            self._check_scene(where, scene, scenes, {HANDS_OFF, _SKIP})
            if scene == _SKIP:
                continue
            start = phases.get(key, key)
            if is_clock(start):
                start = time.fromisoformat(start)
            if start in starts:
                self._mistakes.add(where, f"Another entry also starts at {phases.get(key, key)}.")
            starts[start] = scene
        written = self._mistakes.document.lines
        for phase in phases.keys() - room.schedule.keys():
            if clear and ("defaults", "schedule", phase) not in written:
                self._mistakes.add(
                    (*place, "schedule", phase),
                    f"There is no scene for the phase {phase}. Add it to defaults.schedule or to "
                    "this room. skip makes the room ignore it.",
                )
        if clear and not any(isinstance(start, time) for start in starts):
            self._mistakes.add(
                (*place, "schedule"),
                "The schedule needs an entry with a fixed time. Not every day has a sunrise or "
                "sunset everywhere."
                if starts
                else "The schedule is empty. Add entries such as 22:00: reading.",
            )
        return starts

    def _check_scene(
        self, place: Place, scene: str, scenes: Mapping[str, object], reserved: set[str]
    ) -> None:
        if scene in scenes or scene in reserved:
            return
        if scene in _RESERVED:
            self._mistakes.add(place, f"{scene} only works in a schedule.")
            return
        message = f'There is no scene "{scene}".'
        self._mistakes.add(place, suggest(message, scene, {*scenes, *reserved}))

    def _origin(self, place: Place, *keys: str) -> Place:
        """Where somebody wrote an entry: in the room itself or in the defaults."""
        own = (*place, *keys)
        return own if own in self._mistakes.document.lines else ("defaults", *keys)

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
                self._mistakes.add((*where, "at"), suggest(message, rule.at, room.spots))
                continue
            for position, phase in enumerate(rule.phases):
                if phase not in self._home.phases:
                    message = f'There is no phase "{phase}".'
                    self._mistakes.add(
                        (*where, "phases", position), suggest(message, phase, self._home.phases)
                    )
            sensors = frozenset(
                sensor.zigbee
                for sensor in room.sensors.values()
                if sensor.spot == rule.at and sensor.detects != "daylight"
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
                    "A rule cannot use a Hue scene. Name the lamps in a scene of this room.",
                )
                continue
            self._check_scene((*where, "scene"), rule.scene, scenes, set())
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

    def _rule_lamps(self, where: Place, room: HomeRoom, rule: Rule) -> tuple[UUID, ...]:
        """A scene of the room names its lamps. Any other one concerns the lamps at the spot."""
        own = room.scenes.get(rule.scene)
        if own is not None:
            return tuple(room.lamps[alias].hue for alias in own if alias in room.lamps)
        lamps = tuple(lamp.hue for lamp in room.lamps.values() if lamp.spot == rule.at)
        if not lamps:
            self._mistakes.add(
                (*where, "scene"),
                f"No lamp stands at {rule.at}. Add spot: {rule.at} to one of them, or name the "
                "lamps in a scene of this room.",
            )
        return lamps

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
                f"Adaptive light needs a sensor in {place[-1]} that cannot see the lamps, with "
                "detects: daylight.",
            )
        target = room.bright_above_lux
        if target is None or target <= room.adaptive_step_lux:
            self._mistakes.add(
                where,
                f"Adaptive light needs bright_above_lux in {place[-1]}, above adaptive_step_lux.",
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
            phases=tuple((phase, _bounds(value)) for phase, value in plan.phases.items()),
            interval_seconds=plan.interval,
            hysteresis_lux=room.adaptive_step_lux,
            exempt_scenes=frozenset(
                name for name, scene in scenes.items() if isinstance(scene, HueScene)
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
                self._origin(place, "wake_up", "after"), suggest(message, plan.after, phases)
            )
        if room.adaptive is not None:
            self._mistakes.add(
                self._origin(place, "wake_up"),
                "Adaptive light already sets the brightness. Use either wake_up or adaptive.",
            )
        levels = {name: _levels(recipe) for name, recipe in scenes.items()}
        scene = room.schedule.get(plan.after)
        if scene in levels and levels[scene] is None:
            self._hints.add(
                self._origin(place, "wake_up"),
                f"{scene} keeps its light. Only scenes with one white light for all lamps "
                "brighten slowly.",
            )
        return WakeUp(
            plan.after,
            plan.over,
            tuple((name, value) for name, value in levels.items() if value is not None),
        )


def _daylight_sensors(room: HomeRoom) -> dict[str, Sensor]:
    return {name: item for name, item in room.sensors.items() if item.detects == "daylight"}


def _is_faint(recipe: Recipe | HueScene) -> bool:
    if isinstance(recipe, HueScene):
        return False
    return all(setting.brightness <= _FAINT_BRIGHTNESS for setting in recipe.values())


def _levels(recipe: Recipe | HueScene) -> Levels | None:
    """The white light that every lit lamp of a scene shares, if there is one."""
    if isinstance(recipe, HueScene):
        return None
    lit = [setting for setting in recipe.values() if setting.brightness > 0]
    tones = {(setting.brightness, setting.kelvin, setting.color) for setting in lit}
    if len(tones) != 1:
        return None
    brightness, kelvin, color = tones.pop()
    return None if kelvin is None or color is not None else Levels(brightness, kelvin)


def _daylight_source(room: HomeRoom) -> str | None:
    """The sensor whose light level counts, or None to accept every sensor of the room."""
    if room.daylight_from is not None:
        return room.sensors[room.daylight_from].zigbee
    return next((sensor.zigbee for sensor in _daylight_sensors(room).values()), None)


def _setting(light: Light, *, fixed: bool) -> Setting:
    if light.brightness == 0:
        return Setting(0)
    if fixed:
        return Setting(light.brightness)
    kelvin = None if light.warmth is None else _kelvin(light.warmth)
    return Setting(light.brightness, kelvin, light.color)


def _kelvin(warmth: float) -> int:
    """Spread warmth evenly in mired, where equal steps look equally large."""
    return round(1_000_000 / (_COLDEST_MIRED + (_WARMEST_MIRED - _COLDEST_MIRED) * warmth / 100))


def _bounds(limits: AdaptiveRange) -> Bounds:
    dark, bright = _setting(limits.dark, fixed=False), _setting(limits.bright, fixed=False)
    assert dark.kelvin is not None and bright.kelvin is not None
    return Bounds((bright.brightness, dark.brightness), (dark.kelvin, bright.kelvin))


def _phase_clock(home: Home) -> PhaseClock:
    starts: dict[_Start, str] = {}
    for phase, start in home.phases.items():
        starts[time.fromisoformat(start) if is_clock(start) else start] = phase
    fixed, calendar = _calendar(starts, home)

    def phase_at(local: time | datetime) -> str | None:
        return scheduled_at(local, fixed, calendar)

    return phase_at


def _calendar(
    starts: Mapping[_Start, str], home: Home
) -> tuple[Schedule, Callable[[date], Schedule] | None]:
    fixed = tuple(sorted((at, value) for at, value in starts.items() if isinstance(at, time)))
    location = home.location
    if len(fixed) == len(starts) or location is None:
        return fixed, None

    @lru_cache(maxsize=3)
    def daily(day: date) -> Schedule:
        return _solar_schedule(day, home.timezone, location, starts)

    return fixed, daily


def _solar_schedule(
    day: date, zone: str, location: Location, starts: Mapping[_Start, str]
) -> Schedule:
    observer = Observer(location.latitude, location.longitude)
    result = {}
    for start, value in starts.items():
        if isinstance(start, time):
            result[start] = value
            continue
        event = sunrise if start == "sunrise" else sunset
        try:
            at = event(observer, date=day, tzinfo=ZoneInfo(zone)).time()
            result[at.replace(microsecond=0)] = value
        except ValueError:
            # At polar latitudes some days have no sunrise or sunset.
            continue
    return tuple(sorted(result.items()))
