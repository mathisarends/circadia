import pytest
from doubles.homes import FakeClock, FakeHomeStore

from backend.features.home.application import LiveHome
from backend.features.home.domain import (
    DeviceNotFoundError,
    HomeSnapshot,
    LampState,
    Light,
    SensorState,
)
from backend.features.home.infrastructure.simulation import SimulatedHouse

_DAYLIGHT = Light(80, 20)


class _House:
    def __init__(self, live: LiveHome, clock: FakeClock) -> None:
        self.world = SimulatedHouse(live, clock)
        self._live = live
        self._clock = clock

    def pass_seconds(self, seconds: float) -> None:
        self._clock.now_seconds += seconds
        self.world.advance()

    async def lamp(self, lamp_id: str) -> LampState:
        return (await self._snapshot()).lamps[lamp_id]

    async def sensor(self, sensor_id: str) -> SensorState:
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
    assert not (await house.lamp("f1")).is_on

    house.world.report_motion("s2")
    assert (await house.sensor("s2")).is_active
    assert await house.lamp("f1") == LampState("f1", is_on=True, light=_DAYLIGHT)

    house.pass_seconds(5)
    assert not (await house.sensor("s2")).is_active
    assert (await house.lamp("f1")).is_on

    house.pass_seconds(90)
    assert not (await house.lamp("f1")).is_on


async def test_leaving_empties_the_room_at_once(house: _House) -> None:
    house.world.report_motion("s2")

    house.world.leave("flur")

    assert not (await house.lamp("f1")).is_on


async def test_a_lamp_switched_outside_stays_off_until_the_room_was_empty(
    house: _House,
) -> None:
    house.world.report_motion("s2")

    house.world.switch_lamp("f1", is_on=False)
    house.pass_seconds(10)
    assert not (await house.lamp("f1")).is_on
    assert (await house.lamp("f2")).is_on

    house.world.leave("flur")
    house.world.report_motion("s2")
    assert (await house.lamp("f1")).is_on


async def test_the_automation_waits_until_the_last_screen_lets_go(
    house: _House,
) -> None:
    preview = Light(12, 95)
    await house.world.hold("flur")
    await house.world.hold("flur")
    await house.world.show("flur", {"f1": preview})

    await house.world.release("flur")
    house.pass_seconds(10)
    assert await house.lamp("f1") == LampState("f1", is_on=True, light=preview)

    await house.world.release("flur")
    assert not (await house.lamp("f1")).is_on


async def test_unknown_devices_are_reported(house: _House) -> None:
    with pytest.raises(DeviceNotFoundError):
        house.world.report_motion("f9")
    with pytest.raises(DeviceNotFoundError):
        await house.world.show("flur", {"f9": _DAYLIGHT})
    with pytest.raises(DeviceNotFoundError):
        await house.world.hold("bad")
