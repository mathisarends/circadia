from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time

from backend.features.home.domain import (
    MINUTES_PER_DAY,
    Device,
    Door,
    HeatingStep,
    Home,
    Lamp,
    LampId,
    LampKind,
    Light,
    Phase,
    Room,
    RoomId,
    RoomLight,
    Sensor,
    SensorId,
    SunEvent,
    SunTimes,
    WaitingRoom,
)
from circadia import heating
from circadia.config import Config, HomeRoom, HueVariant, light_scenes
from circadia.reconcile import SensorInventory

from .floorplan import FloorPlan, RoomPlan

SUN_WORDS = {SunEvent.RISE: "sunrise", SunEvent.SET: "sunset"}
_SUN_EVENTS = {word: event for event, word in SUN_WORDS.items()}
_USUAL_SUN = {"sunrise": time(6), "sunset": time(18)}
_DAY_STRIP_STARTS_AT = 240
_UNKNOWN_LIGHT = RoomLight(brightness=50, warmth=50)


@dataclass(frozen=True, slots=True)
class HomeReader:
    config: Config
    plan: FloorPlan
    found: SensorInventory

    def read(self, today: date) -> Home:
        placed = [
            self._room(RoomId(name), plan)
            for name, plan in self.plan.rooms.items()
            if name in self.config.home.rooms or plan.name is not None
        ]
        planned = {room.id for room in placed}
        targets = {
            RoomId(name): _targets(plan, today)
            for name, plan in self.config.heating.items()
        }
        return Home(
            phases=_phases(self.config, today),
            rooms=tuple(placed),
            doors=tuple(
                Door(name, *door.at, horizontal=door.horizontal, width=door.width)
                for name, door in self.plan.doors.items()
            ),
            spare=(*self._unplaced_devices(planned), *self._unassigned_sensors()),
            waiting_rooms=tuple(
                self._waiting_room(RoomId(name))
                for name in self.config.home.rooms
                if name not in planned
            ),
            sun=_sun_times(self.config, today),
            heating=targets,
        )

    def _room(self, name: RoomId, plan: RoomPlan) -> Room:
        settings = self._settings(name)
        x, z = plan.at
        width, depth = plan.size
        return Room(
            x=x,
            z=z,
            width=width,
            depth=depth,
            shape=plan.shape,
            id=name,
            name=settings.name or plan.name or name,
            type=plan.type,
            view_angle=plan.view,
            hold_seconds=settings.turn_off_after,
            lamps=tuple(self._lamps(name, settings, plan)),
            sensors=tuple(self._sensors(name, settings, plan)),
            applied=_room_light(self.config, settings),
            wants_door=plan.wants_door,
            hue_scenes=self._hue_scenes(settings),
            can_adapt=settings.adaptive is not None,
        )

    def _waiting_room(self, name: RoomId) -> WaitingRoom:
        settings = self._settings(name)
        light = _room_light(self.config, settings)
        return WaitingRoom(
            name,
            settings.name or name,
            settings.turn_off_after,
            light,
            hue_scenes=self._hue_scenes(settings),
            can_adapt=settings.adaptive is not None,
        )

    def _hue_scenes(self, settings: HomeRoom) -> dict[str, str]:
        return {
            alias: self._label(str(identifier))
            for alias, identifier in settings.hue_scenes.items()
        }

    def _settings(self, name: str) -> HomeRoom:
        known = name in self.config.home.rooms
        return self.config.settings_for(name) if known else HomeRoom()

    def _lamps(
        self, name: RoomId, settings: HomeRoom, plan: RoomPlan
    ) -> Iterator[Lamp]:
        for alias, lamp in settings.lamps.items():
            place = plan.lamps.get(alias)
            if place is not None:
                label = self._lamp_label(settings, str(lamp.hue))
                yield Lamp(LampId(str(lamp.hue)), label, name, place.kind, *place.at)

    def _sensors(
        self, name: RoomId, settings: HomeRoom, plan: RoomPlan
    ) -> Iterator[Sensor]:
        for alias, sensor in settings.sensors.items():
            if sensor.detects == "climate":
                continue
            place = plan.sensors.get(alias)
            if place is not None:
                label = self._label(sensor.zigbee)
                yield Sensor(
                    SensorId(sensor.zigbee),
                    label,
                    name,
                    *place.at,
                    *place.facing,
                    at_door=place.at_door,
                )

    def _unplaced_devices(self, planned: set[RoomId]) -> Iterator[Device]:
        for name in planned & self.config.home.rooms.keys():
            settings, plan = self._settings(name), self.plan.rooms[name]
            for alias, lamp in settings.lamps.items():
                if alias not in plan.lamps:
                    label = self._lamp_label(settings, str(lamp.hue))
                    yield Lamp(LampId(str(lamp.hue)), label, name, LampKind.FLOOR, 0, 0)
            for alias, sensor in settings.sensors.items():
                if alias not in plan.sensors and sensor.detects != "climate":
                    yield Sensor(
                        SensorId(sensor.zigbee),
                        self._label(sensor.zigbee),
                        name,
                        0,
                        0,
                        0,
                        0,
                        0,
                    )

    def _unassigned_sensors(self) -> Iterator[Sensor]:
        home = self.config.home
        known = {entry.zigbee for entry in home.ignored.values()}
        for room in home.rooms.values():
            known |= {sensor.zigbee for sensor in room.sensors.values()}
            known |= {valve.zigbee for valve in room.thermostats.values()}
        for sensor in self.found.devices:
            if sensor.ieee not in known and sensor.detects != "climate":
                yield Sensor(SensorId(sensor.ieee), sensor.name, None, 0, 0, 0, 0, 0)

    def _lamp_label(self, settings: HomeRoom, identifier: str) -> str:
        hue_room = self._label(str(settings.hue_room))
        return self._label(identifier).removesuffix(f" ({hue_room})")

    def _label(self, identifier: str) -> str:
        return self.config.device_name(identifier)


def _targets(plan: heating.Policy, today: date) -> tuple[HeatingStep, ...]:
    starts = {time(), *(at for at, _ in plan.schedule_on(today))}
    steps = []
    for at in sorted(starts):
        local = datetime.combine(today, at)
        target = heating.target_at(plan, heating.State(away=True), local)
        steps.append(
            HeatingStep(
                minute=_minute_of(at),
                home=plan.temperature_at(local),
                away=target.temperature,
            )
        )
    return tuple(steps)


def _sun_times(config: Config, today: date) -> SunTimes | None:
    times = config.sun_times(today)
    if len(times) < len(SunEvent):
        return None
    return SunTimes(rise=_minute_of(times["sunrise"]), set=_minute_of(times["sunset"]))


def _phases(config: Config, today: date) -> tuple[Phase, ...]:
    starts = config.phase_starts(today)
    phases = []
    for name, phase in config.home.phases.items():
        start = starts.get(name) or _USUAL_SUN[phase.at]
        fade = (
            config.home.defaults.transitions.phase_change
            if phase.fade is None
            else phase.fade
        )
        phases.append(
            Phase(
                id=name,
                name=phase.name or name.capitalize(),
                start=_minute_of(start),
                fade=fade / 60,
                sun=_SUN_EVENTS.get(phase.at),
            )
        )
    return tuple(sorted(phases, key=lambda each: _minutes_into_strip(each.start)))


def _room_light(config: Config, settings: HomeRoom) -> dict[str, RoomLight]:
    return {phase: _light_of(config, settings, phase) for phase in config.home.phases}


def _light_of(config: Config, settings: HomeRoom, phase: str) -> RoomLight:
    scene = settings.schedule.get(phase, "")
    own = light_scenes(settings).get(scene)
    shared = config.home.scenes.get(scene)
    if isinstance(own, HueVariant):
        return _hue_light(settings, own)
    if scene in settings.hue_scenes:
        return RoomLight(100, 50, hue_base=scene)
    if own is not None:
        lamps = {
            str(settings.lamps[alias].hue): Light(light.brightness, light.warmth or 0)
            for alias, light in own.lamps.items()
        }
        return RoomLight(own.brightness, own.warmth or 0, lamps)
    if shared is not None:
        return RoomLight(shared.brightness, shared.warmth or 0)
    if scene in settings.scenes:
        return _light_of_scene(settings, scene)
    return _UNKNOWN_LIGHT


def _light_of_scene(settings: HomeRoom, scene: str) -> RoomLight:
    named = settings.scenes[scene]
    if isinstance(named, HueVariant):
        return _hue_light(settings, named)
    lamps = {str(lamp.hue): Light(0, 0) for lamp in settings.lamps.values()}
    for alias, light in named.items():
        lamps[str(settings.lamps[alias].hue)] = Light(
            light.brightness, light.warmth or 0
        )
    if not lamps:
        return _UNKNOWN_LIGHT
    brightest = max(lamps.values(), key=lambda light: light.brightness)
    return RoomLight(brightest.brightness, brightest.warmth, lamps)


def _hue_light(settings: HomeRoom, variant: HueVariant) -> RoomLight:
    lamps = {}
    for alias, value in variant.lamps.items():
        key = str(settings.lamps[alias].hue)
        if value == "off":
            lamps[key] = Light(0, 0)
        else:
            lamps[key] = Light(value.brightness, value.warmth or 0, color=value.color)
    brightness = variant.brightness
    if brightness is None:
        brightness = (
            100
            if variant.brightness_factor is None
            else variant.brightness_factor * 100
        )
    return RoomLight(
        brightness,
        50,
        lamps,
        hue_base=variant.base,
        absolute=variant.brightness is not None,
        dynamic=variant.dynamic,
        adaptive=variant.adaptive,
    )


def _minute_of(clock: time) -> int:
    return clock.hour * 60 + clock.minute


def _minutes_into_strip(minute: float) -> float:
    return (minute - _DAY_STRIP_STARTS_AT) % MINUTES_PER_DAY
