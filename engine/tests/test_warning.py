"""The lamps dim before lights-out, and whoever is still there gets their light back."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from homes import Entries, example
from hue_bridge import FakeBridge

from circadia.adapters.journal import JsonLog
from circadia.adapters.offline import NoPublisher, RecordingLights, VirtualClock
from circadia.application import Engine, LightUnavailable
from circadia.domain import (
    ApplyScene,
    Dim,
    Event,
    LightAvailabilityEvent,
    LightCommand,
    ManualLightChangeEvent,
    ModeEvent,
    OffRequestedEvent,
    PauseAutomaticScenesEvent,
    RestoreManual,
    SceneRequestedEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    TurnOff,
    Undim,
    ZigbeeBridgeAvailabilityEvent,
    reason,
)

ROOM = "wohnzimmer"
DOOR = "0x0000000000000001"
FLOOR = "00000000-0000-4000-8000-000000000001"
TV = "00000000-0000-4000-8000-000000000002"
CEILING = "00000000-0000-4000-8000-000000000003"
WITHOUT_PRESENCE_SENSORS: Entries = {
    f"rooms/{ROOM}/sensors/sofa": None,
    f"rooms/{ROOM}/sensors/esstisch": None,
}
LIGHTS_OUT = 300
WARNING = Dim(0.4, 3)


def virtual_clock(hour: int = 12) -> VirtualClock:
    return VirtualClock(
        datetime(2026, 12, 12, hour, tzinfo=UTC), ZoneInfo("Europe/Berlin")
    )


class Visit:
    def __init__(
        self,
        entries: Entries | None = None,
        hour: int = 12,
        *,
        warn: str | None = "15s",
    ) -> None:
        self.clock = virtual_clock(hour)
        self.lamps = RecordingLights()
        room = {**WITHOUT_PRESENCE_SENSORS, **(entries or {})}
        if warn is not None:
            room[f"rooms/{ROOM}/transitions/warn"] = warn
        self.config = example("ambient", room)
        log = JsonLog(self.clock)
        policies = self.config.policies()
        self.engine = Engine(policies, self.clock, self.lamps, NoPublisher(), log)

    async def begin(self) -> None:
        await self.handle(ZigbeeBridgeAvailabilityEvent(online=True))
        for sensor in self.config.sensors_for(ROOM):
            await self.handle(SensorAvailabilityEvent(sensor, online=True))
        await self.handle(SensorReportEvent(DOOR, active=True))

    async def handle(self, event: Event, at: int | None = None) -> list[LightCommand]:
        if at is not None:
            self.clock.seconds = at
        before = len(self.lamps.commands)
        await self.engine.handle(ROOM, event)
        return [command for _, command in self.lamps.commands[before:]]

    @property
    def reason(self) -> str:
        state = self.engine.states[ROOM]
        return reason(self.engine.policy(ROOM), state, self.clock.seconds)


async def warned(entries: Entries | None = None, hour: int = 12) -> Visit:
    visit = Visit(entries, hour)
    await visit.begin()
    assert await visit.handle(TickEvent(), LIGHTS_OUT) == [WARNING]
    return visit


async def test_the_lamps_dim_wait_and_then_fade_out() -> None:
    visit = await warned()
    assert visit.reason == "warning"
    assert visit.engine.states[ROOM].occupied
    assert await visit.handle(TickEvent(), 314) == []
    assert await visit.handle(TickEvent(), 315) == [TurnOff(8)]
    assert visit.reason == "fading_out"
    assert not visit.engine.states[ROOM].occupied


async def test_motion_returns_the_light_and_keeps_an_adjusted_lamp() -> None:
    visit = Visit()
    await visit.begin()
    await visit.handle(
        ManualLightChangeEvent(
            on=True, light=FLOOR, properties=frozenset({"brightness"})
        ),
        100,
    )
    assert await visit.handle(TickEvent(), LIGHTS_OUT) == [WARNING]
    assert await visit.handle(SensorReportEvent(DOOR, active=True), 310) == [Undim(0.5)]
    assert [hold.light for hold in visit.engine.states[ROOM].context.holds] == [FLOOR]
    assert visit.reason == "manual_lights"
    assert await visit.handle(TickEvent(), 609) == []
    assert await visit.handle(TickEvent(), 610) == [WARNING]


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        (
            ManualLightChangeEvent(
                on=True, light=FLOOR, properties=frozenset({"brightness"})
            ),
            [Undim(0.5)],
        ),
        (PauseAutomaticScenesEvent(), [Undim(0.5)]),
        (ModeEvent("movie"), [ApplyScene("kino", 0.2)]),
        (SceneRequestedEvent("warm"), [ApplyScene("warm", 0.2)]),
        (OffRequestedEvent(), [TurnOff()]),
        (ManualLightChangeEvent(on=False), []),
    ],
)
async def test_using_the_lights_ends_the_warning(
    event: Event, expected: list[LightCommand]
) -> None:
    visit = await warned()
    assert await visit.handle(event, 305) == expected
    assert visit.reason != "warning"
    assert await visit.handle(TickEvent(), 315) == []
    assert visit.engine.states[ROOM].occupied


async def test_a_mode_brightens_lamps_that_keep_a_manual_setting() -> None:
    visit = Visit()
    await visit.begin()
    await visit.handle(
        ManualLightChangeEvent(
            on=True, light=FLOOR, properties=frozenset({"brightness"})
        ),
        100,
    )
    await visit.handle(TickEvent(), LIGHTS_OUT)
    floor = frozenset({FLOOR})
    expected = ApplyScene("kino", 0.2, protected=floor, restore=floor)
    assert await visit.handle(ModeEvent("movie"), 305) == [expected]


async def test_a_phase_waits_until_somebody_is_back() -> None:
    warm_at_lights_out = {f"rooms/{ROOM}/schedule": {"13:05": "warm"}}
    visit = Visit(warm_at_lights_out)
    await visit.begin()
    assert await visit.handle(TickEvent(), 299) == []
    assert await visit.handle(TickEvent(), LIGHTS_OUT) == [WARNING]
    assert await visit.handle(TickEvent(), 301) == []
    assert await visit.handle(SensorReportEvent(DOOR, active=True), 302) == [Undim(0.5)]
    assert await visit.handle(TickEvent(), 303) == [ApplyScene("warm", 900)]


async def test_an_offline_sensor_ends_the_warning_and_leaves_the_light_on() -> None:
    visit = await warned()
    assert await visit.handle(SensorAvailabilityEvent(DOOR, online=False), 305) == []
    assert await visit.handle(TickEvent(), 306) == [Undim(0.5)]
    assert await visit.handle(TickEvent(), 900) == []


async def test_a_failed_warning_is_skipped() -> None:
    visit = Visit()
    await visit.begin()
    visit.lamps.available = False
    assert await visit.handle(TickEvent(), LIGHTS_OUT) == []
    visit.lamps.available = True
    assert await visit.handle(TickEvent(), 315) == [TurnOff(8)]


async def test_a_return_is_retried_until_the_lamps_answer() -> None:
    visit = Visit()
    await visit.begin()
    await visit.handle(
        ManualLightChangeEvent(
            on=True, light=None, properties=frozenset({"brightness"})
        ),
        100,
    )
    await visit.handle(TickEvent(), LIGHTS_OUT)
    visit.lamps.available = False
    assert await visit.handle(SensorReportEvent(DOOR, active=True), 305) == []
    visit.lamps.available = True
    assert await visit.handle(TickEvent(), 309) == []
    everything = frozenset({FLOOR, TV, CEILING})
    assert await visit.handle(TickEvent(), 310) == [RestoreManual(everything, 0.2)]


async def test_a_faint_scene_only_fades_out() -> None:
    visit = Visit(hour=23)
    await visit.begin()
    assert await visit.handle(TickEvent(), LIGHTS_OUT) == [TurnOff(8)]


async def test_without_warn_the_lamps_fade_out_at_once() -> None:
    visit = Visit(warn=None)
    await visit.begin()
    assert await visit.handle(TickEvent(), LIGHTS_OUT) == [TurnOff(8)]


@pytest.mark.parametrize(
    ("entries", "seconds"),
    [
        pytest.param({}, {"wohnzimmer": 0, "flur": 0}, id="unset"),
        pytest.param(
            {"defaults/transitions/warn": "20s"},
            {"wohnzimmer": 20, "flur": 20},
            id="default",
        ),
        pytest.param(
            {"rooms/flur/transitions/warn": "15s"},
            {"wohnzimmer": 0, "flur": 15},
            id="one_room",
        ),
    ],
)
def test_only_rooms_that_set_warn_dim_first(
    entries: Entries, seconds: dict[str, float]
) -> None:
    policies = example("ambient", entries).policies()
    assert {room: p.transitions.warn_seconds for room, p in policies.items()} == seconds


async def test_hue_dims_lit_lamps_by_share_and_returns_their_brightness() -> None:
    config = example("ambient")
    clock = virtual_clock()
    bridge = FakeBridge()
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []
    async with bridge.follow(
        config, clock, lambda _room, event: reports.append(event)
    ) as lights:
        await lights.apply(ROOM, ApplyScene("abendrot"))
        clock.seconds = 100
        bridge.report("light", FLOOR, dimming={"brightness": 50})
        await bridge.settle()
        assert len(reports) == 1
        bridge.writes.clear()
        assert await lights.apply(ROOM, WARNING) is True
        slow = {"duration": 3000}
        assert bridge.writes == [
            (FLOOR, {"dimming": {"brightness": 20}, "dynamics": slow}),
            (TV, {"dimming": {"brightness": 8}, "dynamics": slow}),
        ]
        late_confirmations = (103, 112)
        for clock.seconds in late_confirmations:
            bridge.report("light", FLOOR, on={"on": True}, dimming={"brightness": 20.2})
            bridge.report("light", TV, dimming={"brightness": 7.9})
            await bridge.settle()
        assert len(reports) == 1
        bridge.writes.clear()
        await lights.apply(ROOM, Undim(0.5))
        fast = {"duration": 500}
        assert bridge.writes == [
            (FLOOR, {"dimming": {"brightness": 50}, "dynamics": fast}),
            (TV, {"dimming": {"brightness": 20}, "dynamics": fast}),
        ]


async def test_hue_notices_somebody_dimming_during_the_warning() -> None:
    config = example("ambient")
    clock = virtual_clock()
    bridge = FakeBridge()
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []
    async with bridge.follow(
        config, clock, lambda _room, event: reports.append(event)
    ) as lights:
        await lights.apply(ROOM, ApplyScene("abendrot"))
        clock.seconds = 100
        await lights.apply(ROOM, WARNING)
        clock.seconds = 110
        bridge.report("light", FLOOR, dimming={"brightness": 70})
        await bridge.settle()
        assert reports == [
            ManualLightChangeEvent(
                on=True, light=FLOOR, properties=frozenset({"brightness"})
            )
        ]
        bridge.writes.clear()
        await lights.apply(ROOM, Undim(0.5))
        brightness = {light: write["dimming"] for light, write in bridge.writes}
        assert brightness == {FLOOR: {"brightness": 70}, TV: {"brightness": 20}}


async def test_hue_catches_up_with_a_change_during_an_outage() -> None:
    config = example("ambient")
    clock = virtual_clock()
    bridge = FakeBridge()
    for light in (FLOOR, TV, CEILING):
        row = {
            "id": light,
            "owner": {"rid": light, "rtype": "device"},
            "metadata": {"name": light},
        }
        bridge.inventory["light"].append(
            {**row, "on": {"on": True}, "dimming": {"brightness": 85}}
        )
    floor, *others = bridge.inventory["light"]
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []
    async with bridge.follow(
        config, clock, lambda _room, event: reports.append(event)
    ) as lights:
        await lights.apply(ROOM, WARNING)
        clock.seconds = 5
        floor["dimming"] = {"brightness": 70}
        for row in others:
            row["dimming"] = {"brightness": 34}
        bridge.disconnect()
        await bridge.settle()
        assert reports == [
            ManualLightChangeEvent(
                on=True, light=FLOOR, properties=frozenset({"brightness"})
            )
        ]
        bridge.writes.clear()
        await lights.apply(ROOM, WARNING)
        assert dict(bridge.writes)[FLOOR]["dimming"] == {"brightness": 28}
        bridge.writes.clear()
        await lights.apply(ROOM, Undim())
        assert [write["dimming"] for _, write in bridge.writes] == [
            {"brightness": 70},
            {"brightness": 85},
            {"brightness": 85},
        ]


async def test_hue_never_brightens_a_lamp_in_the_middle_of_a_slow_fade() -> None:
    config = example("ambient")
    clock = virtual_clock()
    bridge = FakeBridge()
    reports: list[ManualLightChangeEvent | LightAvailabilityEvent] = []
    async with bridge.follow(
        config, clock, lambda _room, event: reports.append(event)
    ) as lights:
        await lights.apply(ROOM, ApplyScene("orientierung"))
        clock.seconds = 100
        fade_seconds = 900
        await lights.apply(ROOM, ApplyScene("hell", fade_seconds))
        clock.seconds += fade_seconds // 10
        bridge.writes.clear()
        await lights.apply(ROOM, WARNING)
        assert [write["dimming"] for _, write in bridge.writes] == [
            {"brightness": 5.2}
        ] * 3
        clock.seconds = 205
        await lights.apply(ROOM, TurnOff(8))
        clock.seconds = 209
        halfway_down = {"brightness": 2.6}
        bridge.report("light", FLOOR, dimming=halfway_down)
        await bridge.settle()
        bridge.report("light", FLOOR, on={"on": False})
        await bridge.settle()
        assert reports == []


async def test_hue_reports_a_warning_that_no_lamp_can_show() -> None:
    config = example("ambient")
    bridge = FakeBridge()
    async with bridge.follow(
        config, virtual_clock(), lambda _room, _event: None
    ) as lights:
        await lights.apply(ROOM, TurnOff())
        bridge.writes.clear()
        assert await lights.apply(ROOM, WARNING) is False
        assert bridge.writes == []
    with pytest.raises(LightUnavailable):
        await lights.apply(ROOM, WARNING)
