from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from circadia.adapters.offline import (
    NoPublisher,
    RecordingLights,
    SilentJournal,
    VirtualClock,
)
from circadia.adapters.room_api import state_payload
from circadia.application import Engine
from circadia.config import ConfigError, load, parse
from circadia.domain import (
    Advice,
    AiringEvent,
    AirReportEvent,
    ApplyScene,
    Dim,
    Event,
    ManualLightChangeEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    TurnOff,
    Undim,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.reconcile import FoundSensor

HOME = load(Path("config/climate.yml"))
ROOM = "wohnzimmer"
SENSOR = "0x0000000000000002"
DOOR = "0x0000000000000001"
HIGH = AirReportEvent(SENSOR, temperature=21, humidity=65)
WINTER = AirReportEvent(None, temperature=3, humidity=90)
SUMMER = AirReportEvent(None, temperature=28, humidity=60)
ENTER = SensorReportEvent(DOOR, active=True, lux=5)


class Visit:
    def __init__(self) -> None:
        self.clock = VirtualClock(
            datetime(2026, 1, 1, 11, tzinfo=UTC), ZoneInfo(HOME.timezone)
        )
        self.lights = RecordingLights()
        self.engine = Engine(
            HOME.policies(), self.clock, self.lights, NoPublisher(), SilentJournal()
        )

    async def send(self, at: float, *events: Event) -> None:
        self.clock.seconds = at
        for event in events:
            await self.engine.handle(ROOM, event)

    async def tick(self, at: float) -> None:
        await self.send(at, TickEvent())

    @property
    def advice(self) -> Advice:
        plan = self.engine.policy(ROOM).climate
        assert plan
        return self.engine.states[ROOM].climate.advice(plan)


@pytest.fixture
async def visit() -> Visit:
    visit = Visit()
    await visit.send(
        0,
        ZigbeeBridgeAvailabilityEvent(online=True),
        SensorAvailabilityEvent(DOOR, online=True),
        HIGH,
        WINTER,
    )
    return visit


async def test_winter_entry_pulses_twice_without_restarting_countdown(
    visit: Visit,
) -> None:
    await visit.tick(599)
    assert visit.advice == Advice.WAIT
    await visit.tick(600)
    assert visit.advice == Advice.VENTILATE
    assert visit.lights.commands == []
    await visit.send(601, ENTER)
    await visit.send(601.1, ENTER)
    await visit.send(601.2, AirReportEvent(SENSOR, humidity=64))
    for at in (601.5, 602, 602.5, 603, 604):
        await visit.tick(at)
    assert visit.lights.commands == [
        (ROOM, ApplyScene("warm")),
        (ROOM, Dim(0.44, 0.2)),
        (ROOM, Undim(0.2)),
        (ROOM, Dim(0.44, 0.2)),
        (ROOM, Undim(0.2)),
    ]
    state = visit.engine.states[ROOM]
    assert state.vacancy_deadline == pytest.approx(631.1)
    assert state.light_on and state.applied_scene == "warm"
    await visit.tick(632)
    await visit.send(633, ENTER)
    assert visit.engine.states[ROOM].climate.pulse is None


async def test_weather_changes_while_occupied_wait_for_a_new_visit(
    visit: Visit,
) -> None:
    await visit.send(600, SUMMER, ENTER)
    assert visit.advice == Advice.OUTSIDE_HUMID
    await visit.send(602, WINTER, ENTER)
    assert visit.engine.states[ROOM].climate.pulse is None
    await visit.tick(634)
    await visit.send(635, ENTER)
    assert visit.engine.states[ROOM].climate.pulse


async def test_manual_changes_interrupt_a_signal_without_restoring_over_them(
    visit: Visit,
) -> None:
    await visit.send(600, ENTER)
    await visit.tick(601)
    assert isinstance(visit.lights.commands[-1][1], Dim)
    await visit.send(601.2, ManualLightChangeEvent(on=False))
    await visit.tick(602)
    assert visit.engine.states[ROOM].climate.pulse is None
    assert not visit.engine.states[ROOM].light_on
    assert len(visit.lights.commands) == 2


@pytest.mark.parametrize("lux", [5, 500])
async def test_removing_the_sensor_mid_signal_restores_light(
    visit: Visit, lux: int
) -> None:
    await visit.send(600, replace(ENTER, lux=lux))
    await visit.tick(601)
    assert isinstance(visit.lights.commands[-1][1], Dim)
    policy = visit.engine.policy(ROOM)
    updated = replace(policy, rules=replace(policy.rules, climate=None))
    visit.engine.update_policies({ROOM: updated}, changed_scenes={})
    await visit.tick(602)
    expected = TurnOff(0.2, temporary=True) if lux == 500 else Undim(0.2)
    assert visit.lights.commands[-1] == (ROOM, expected)
    assert visit.engine.states[ROOM].climate.pulse is None


async def test_night_and_missing_weather_are_quiet(visit: Visit) -> None:
    await visit.send(3000, ENTER)
    assert visit.advice == Advice.UNKNOWN
    assert visit.engine.states[ROOM].climate.pulse is None
    await visit.tick(3031)
    await visit.send(43200, HIGH, WINTER)
    await visit.send(43800, ENTER)
    assert visit.advice == Advice.VENTILATE
    assert visit.engine.states[ROOM].climate.pulse is None


async def test_signal_can_repeat_on_a_later_visit(visit: Visit) -> None:
    await visit.send(600, ENTER)
    for at in (601, 602, 603, 604, 631):
        await visit.tick(at)
    await visit.send(4205, WINTER, ENTER)
    assert visit.engine.states[ROOM].climate.pulse


async def test_airing_and_stale_or_partial_readings(visit: Visit) -> None:
    await visit.send(600, AiringEvent(active=True), ENTER)
    assert visit.advice == Advice.AIRING
    assert visit.engine.states[ROOM].climate.pulse is None
    await visit.send(
        610, AiringEvent(active=False), AirReportEvent(SENSOR, humidity=58)
    )
    assert visit.advice == Advice.VENTILATE
    await visit.send(620, AirReportEvent(SENSOR, humidity=55))
    assert visit.advice == Advice.NORMAL
    await visit.send(700, HIGH)
    await visit.tick(2701)
    assert visit.advice == Advice.UNKNOWN
    await visit.send(2702, WINTER, AirReportEvent(SENSOR, temperature=18))
    assert visit.advice == Advice.VENTILATE
    await visit.send(2703, SensorAvailabilityEvent(SENSOR, online=False))
    assert visit.advice == Advice.UNKNOWN
    await visit.send(2704, AirReportEvent(SENSOR, humidity=80))
    assert visit.advice == Advice.UNKNOWN


async def test_daylight_restores_an_unlit_room_and_manual_off_wins(
    visit: Visit,
) -> None:
    await visit.send(600, SensorReportEvent(DOOR, active=True, lux=500))
    for at in (601, 602, 603, 604):
        await visit.tick(at)
    assert visit.lights.commands[-1] == (ROOM, TurnOff(0.2, temporary=True))
    assert visit.engine.states[ROOM].light_on is False
    await visit.send(610, ManualLightChangeEvent(on=False))
    await visit.send(611, ENTER)
    assert not visit.engine.states[ROOM].light_on


async def test_climate_is_not_motion_and_reports_grams_per_cubic_metre(
    visit: Visit,
) -> None:
    state = visit.engine.states[ROOM]
    assert state.occupied is None
    policy = visit.engine.policy(ROOM)
    assert policy.sensors == {DOOR}
    device = FoundSensor(
        name="air", ieee=SENSOR, capabilities=("temperature", "humidity", "battery")
    )
    assert device.detects == "climate"
    visit.clock.seconds = 600
    data = state_payload(
        state,
        policy=policy,
        zigbee_is_ready=True,
        observed=visit.clock.local(),
        elapsed=visit.clock.elapsed(),
    )["climate"]
    assert data["temperature_at"] == "2026-01-01T12:00:00+01:00"
    assert data["indoor_g_m3"] == pytest.approx(11.9, abs=0.1)
    assert data["outdoor_g_m3"] == pytest.approx(5.35, abs=0.1)
    assert data["advice"] == "ventilate"


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("humidity_below: 55", "humidity_below: 61", "lower"),
        ("detects: climate", "detects: motion", "climate"),
        ("detects: motion", "detects: daylight", "motion"),
        ("location: {latitude: 52.52, longitude: 13.405}", "", "location"),
    ],
)
def test_bad_climate_plans(old: str, new: str, problem: str) -> None:
    with pytest.raises(ConfigError, match=problem):
        parse(Path("config/climate.yml").read_text(encoding="utf-8").replace(old, new))
