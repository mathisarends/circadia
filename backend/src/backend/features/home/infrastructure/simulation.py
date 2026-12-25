from collections import Counter
from collections.abc import Mapping

from backend.features.home.application import (
    HomeClock,
    LiveHome,
    OutsideWorld,
    RoomPreview,
)
from backend.features.home.domain import (
    DeviceNotFoundError,
    LampId,
    LampState,
    Light,
    Room,
    RoomId,
    SensorId,
    SensorState,
    light_at,
)

_MOTION_LASTS_SECONDS = 2
_WARM_WHITE = Light(brightness=50, warmth=60)
_RESIDENT_ROOM = "arbeitszimmer"
_USUAL_BATTERY = 90.0
_LOW_BATTERIES = {"0x0000000000000002": 12.0}


class SimulatedHouse(RoomPreview, OutsideWorld):
    def __init__(self, live: LiveHome, clock: HomeClock) -> None:
        self._live = live
        self._clock = clock
        self._lamps: dict[LampId, LampState] = {}
        self._active_until: dict[SensorId, float] = {}
        self._lit_until: dict[RoomId, float] = {}
        self._switched_by_hand: set[LampId] = set()
        self._holders: Counter[RoomId] = Counter()

    def advance(self) -> None:
        now = self._clock.elapsed_seconds()
        for room in self._live.home.rooms:
            self._advance(room, now)

    def report_motion(self, sensor_id: SensorId) -> None:
        self._require_device(sensor_id)
        ends_at = self._clock.elapsed_seconds() + _MOTION_LASTS_SECONDS
        self._active_until[sensor_id] = max(
            ends_at, self._active_until.get(sensor_id, 0)
        )
        self.advance()

    def leave(self, room_id: RoomId) -> None:
        for sensor in self._room(room_id).sensors:
            self._active_until.pop(sensor.id, None)
        self._lit_until.pop(room_id, None)
        self.advance()

    def switch_lamp(self, lamp_id: LampId, *, is_on: bool) -> None:
        self._require_device(lamp_id)
        self._switched_by_hand.add(lamp_id)
        self._set(lamp_id, self._light_of(lamp_id), is_on=is_on)

    async def hold(self, room_id: RoomId) -> None:
        self._room(room_id)
        self._holders[room_id] += 1

    async def show(self, room_id: RoomId, lights: Mapping[LampId, Light]) -> None:
        lamps = {lamp.id for lamp in self._room(room_id).lamps}
        if not lights.keys() <= lamps:
            raise DeviceNotFoundError
        for lamp_id, light in lights.items():
            self._set(lamp_id, light, is_on=light.brightness > 0)

    async def release(self, room_id: RoomId) -> None:
        self._holders[room_id] -= 1
        self.advance()

    def _advance(self, room: Room, now: float) -> None:
        for sensor in room.sensors:
            sees_resident = room.id == _RESIDENT_ROOM
            is_active = sees_resident or self._active_until.get(sensor.id, 0) > now
            if is_active:
                self._lit_until[room.id] = now + room.hold_seconds
            battery = _LOW_BATTERIES.get(sensor.id, _USUAL_BATTERY)
            self._live.report(SensorState(sensor.id, is_active, battery))
        if self._holders[room.id] > 0:
            return
        is_occupied = self._lit_until.get(room.id, 0) > now
        if not is_occupied:
            self._switched_by_hand -= {lamp.id for lamp in room.lamps}
        phases, minute = self._live.home.phases, self._clock.minute()
        for lamp in room.lamps:
            if lamp.id not in self._switched_by_hand:
                light = light_at(
                    minute,
                    phases,
                    lambda phase, lamp=lamp: room.applied[phase].of(lamp.id),
                )
                self._set(lamp.id, light, is_on=is_occupied)

    def _set(self, lamp_id: LampId, light: Light, *, is_on: bool) -> None:
        shown = Light(round(light.brightness, 1), round(light.warmth, 1))
        self._lamps[lamp_id] = LampState(lamp_id, is_on, shown)
        self._live.report(self._lamps[lamp_id])

    def _light_of(self, lamp_id: LampId) -> Light:
        state = self._lamps.get(lamp_id)
        return _WARM_WHITE if state is None else state.light

    def _require_device(self, device_id: LampId | SensorId) -> None:
        for room in self._live.home.rooms:
            if any(device.id == device_id for device in room.devices):
                return
        raise DeviceNotFoundError

    def _room(self, room_id: RoomId) -> Room:
        room = next(
            (room for room in self._live.home.rooms if room.id == room_id), None
        )
        if room is None:
            raise DeviceNotFoundError
        return room
