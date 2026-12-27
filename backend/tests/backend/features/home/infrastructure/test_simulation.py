import pytest
from doubles.homes import FakeClock, FakeHomeStore

from backend.features.home.application import LiveHome
from backend.features.home.domain import (
    DeviceNotFoundError,
    HomeSnapshot,
    LampId,
    LampState,
    Light,
    RoomId,
    SensorId,
    SensorState,
)
from backend.features.home.infrastructure.simulation import SimulatedHouse

_DAYLIGHT = Light(80, 20)
_HALLWAY = RoomId("flur")
_BACK_LAMP = LampId("f1")
_FRONT_LAMP = LampId("f2")
_DOOR_SENSOR = SensorId("s2")


class _House:
    def __init__(self, live: LiveHome, clock: FakeClock) -> None:
        self.world = SimulatedHouse(live, clock)
        self._live = live
        self._clock = clock

    def pass_seconds(self, seconds: float) -> None:
        self._clock.now_seconds += seconds
        self.world.advance()

    async def lamp(self, lamp_id: LampId) -> LampState:
        return (await self._snapshot()).lamps[lamp_id]

    async def sensor(self, sensor_id: SensorId) -> SensorState:
        return (await self._snapshot()).sensors[sensor_id]

    async def _snapshot(self) -> HomeSnapshot:
        snapshot = await anext(aiter(self._live.watch()))
        assert isinstance(snapshot, HomeSnapshot)
        return snapshot


@pytest.fixture
async def house() -> _House:
    clock = FakeClock()
    live = LiveHome(FakeHomeStore(), clock)
    await live.load()
    house = _House(live, clock)
    house.world.advance()
    return house


async def test_motion_lights_the_room_until_its_time_is_over(house: _House) -> None:
    assert not (await house.lamp(_BACK_LAMP)).is_on

    house.world.report_motion(_DOOR_SENSOR)
    assert (await house.sensor(_DOOR_SENSOR)).is_active
    assert await house.lamp(_BACK_LAMP) == LampState(
        _BACK_LAMP, is_on=True, light=_DAYLIGHT
    )

    house.pass_seconds(5)
    assert not (await house.sensor(_DOOR_SENSOR)).is_active
    assert (await house.lamp(_BACK_LAMP)).is_on

    house.pass_seconds(90)
    assert not (await house.lamp(_BACK_LAMP)).is_on


async def test_leaving_empties_the_room_at_once(house: _House) -> None:
    house.world.report_motion(_DOOR_SENSOR)

    house.world.leave(_HALLWAY)

    assert not (await house.lamp(_BACK_LAMP)).is_on


async def test_a_lamp_switched_outside_stays_off_until_the_room_was_empty(
    house: _House,
) -> None:
    house.world.report_motion(_DOOR_SENSOR)

    house.world.switch_lamp(_BACK_LAMP, is_on=False)
    house.pass_seconds(10)
    assert not (await house.lamp(_BACK_LAMP)).is_on
    assert (await house.lamp(_FRONT_LAMP)).is_on

    house.world.leave(_HALLWAY)
    house.world.report_motion(_DOOR_SENSOR)
    assert (await house.lamp(_BACK_LAMP)).is_on


async def test_the_automation_waits_until_the_last_screen_lets_go(
    house: _House,
) -> None:
    preview = Light(12, 95)
    await house.world.hold(_HALLWAY)
    await house.world.hold(_HALLWAY)
    await house.world.show(_HALLWAY, {_BACK_LAMP: preview})

    await house.world.release(_HALLWAY)
    house.pass_seconds(10)
    assert await house.lamp(_BACK_LAMP) == LampState(
        _BACK_LAMP, is_on=True, light=preview
    )

    await house.world.release(_HALLWAY)
    assert not (await house.lamp(_BACK_LAMP)).is_on


async def test_unknown_devices_are_reported(house: _House) -> None:
    with pytest.raises(DeviceNotFoundError):
        house.world.report_motion(SensorId("f9"))
    with pytest.raises(DeviceNotFoundError):
        await house.world.show(_HALLWAY, {LampId("f9"): _DAYLIGHT})
    with pytest.raises(DeviceNotFoundError):
        await house.world.hold(RoomId("bad"))
