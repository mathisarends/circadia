"""The first visit of the morning starts with the light of the night and brightens slowly."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from homes import Entries, edited, example, write_example

from circadia.adapters.journal import JsonLog
from circadia.adapters.offline import NoPublisher, RecordingLights, VirtualClock
from circadia.application import Engine
from circadia.cli import main
from circadia.config import ConfigError, parse
from circadia.domain import (
    ApplyScene,
    Event,
    Levels,
    LightCommand,
    ManualLightChangeEvent,
    ModeEvent,
    SceneRequestedEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    TurnOff,
    ZigbeeBridgeAvailabilityEvent,
)

ROOM = "flur"
DOOR = "0x0000000000000005"
LAMP = "00000000-0000-4000-8000-000000000004"
# The hallway turns its light off 30 seconds after the last motion and fades out over 3.
WAKE_UP: Entries = {
    f"rooms/{ROOM}/wake_up": {"after": "day", "over": "10m"},
    f"rooms/{ROOM}/transitions/enter": "200ms",
}
# The clock starts at 06:00 in Berlin, half an hour before the phase day.
DAY = 3600
NIGHT_LIGHT = Levels(5, 2198)
HALFWAY = Levels(45, 2834)
REST_OF_RAMP = ApplyScene("hell", 599, only=frozenset({LAMP}))


class Hallway:
    """Mornings in the hallway. Every command is recorded."""

    def __init__(self, entries: Entries | None = None, *, hour: int = 5) -> None:
        self.clock = VirtualClock(
            datetime(2026, 12, 12, hour, tzinfo=UTC), ZoneInfo("Europe/Berlin")
        )
        self.lamps = RecordingLights()
        config = example("ambient", {**WAKE_UP, **(entries or {})})
        self.engine = Engine(
            config.policies(), self.clock, self.lamps, NoPublisher(), JsonLog(self.clock)
        )

    async def begin(self) -> None:
        await self.handle(ZigbeeBridgeAvailabilityEvent(True))
        await self.handle(SensorAvailabilityEvent(DOOR, True))
        await self.handle(TickEvent())

    async def handle(self, event: Event, at: int | None = None) -> list[LightCommand]:
        """Return the commands that this event caused."""
        if at is not None:
            self.clock.seconds = at
        before = len(self.lamps.commands)
        await self.engine.handle(ROOM, event)
        return [command for _, command in self.lamps.commands[before:]]

    async def visit(self, at: int) -> list[LightCommand]:
        """Walk through, and return what happened until the light is out again."""
        commands = await self.handle(SensorReportEvent(DOOR, True), at)
        commands += await self.handle(TickEvent(), at + 1)
        commands += await self.handle(TickEvent(), at + 30)
        return commands


async def morning(entries: Entries | None = None) -> Hallway:
    hallway = Hallway(entries)
    await hallway.begin()
    return hallway


async def test_the_first_visit_of_the_day_starts_with_the_night_light() -> None:
    hallway = await morning()
    assert await hallway.handle(SensorReportEvent(DOOR, True), DAY) == [
        ApplyScene("hell", 0.2, levels=NIGHT_LIGHT)
    ]
    assert await hallway.handle(TickEvent(), DAY + 1) == [REST_OF_RAMP]
    assert await hallway.handle(TickEvent(), DAY + 2) == []
    assert await hallway.handle(SensorReportEvent(DOOR, True), DAY + 10) == []


async def test_a_later_visit_continues_the_ramp_where_it_is() -> None:
    hallway = await morning()
    assert await hallway.visit(DAY) == [
        ApplyScene("hell", 0.2, levels=NIGHT_LIGHT),
        REST_OF_RAMP,
        TurnOff(3),
    ]
    assert await hallway.visit(DAY + 300) == [
        ApplyScene("hell", 0.2, levels=HALFWAY),
        ApplyScene("hell", 299, only=frozenset({LAMP})),
        TurnOff(3),
    ]
    assert await hallway.visit(DAY + 600) == [ApplyScene("hell", 0.2), TurnOff(3)]


async def test_the_ramp_waits_for_the_next_night() -> None:
    hallway = await morning()
    await hallway.visit(DAY)
    assert await hallway.visit(DAY + 900) == [ApplyScene("hell", 0.2), TurnOff(3)]
    await hallway.handle(TickEvent(), DAY + 24 * 3600 - 3600)
    assert await hallway.visit(DAY + 24 * 3600) == [
        ApplyScene("hell", 0.2, levels=NIGHT_LIGHT),
        REST_OF_RAMP,
        TurnOff(3),
    ]


async def test_a_night_visit_keeps_the_night_light() -> None:
    hallway = await morning()
    assert await hallway.visit(60) == [ApplyScene("orientierung", 0.2), TurnOff(3)]


async def test_without_a_night_the_day_keeps_its_light() -> None:
    hallway = Hallway(hour=7)
    await hallway.begin()
    assert await hallway.visit(0) == [ApplyScene("hell", 0.2), TurnOff(3)]


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        (SceneRequestedEvent("warm"), ApplyScene("warm", 0.2)),
        (ModeEvent("movie"), ApplyScene("orientierung", 0.2)),
    ],
)
async def test_a_choice_during_the_ramp_ends_it(event: Event, expected: ApplyScene) -> None:
    hallway = await morning({f"rooms/{ROOM}/modes": {"movie": "orientierung"}})
    await hallway.handle(SensorReportEvent(DOOR, True), DAY)
    assert await hallway.handle(event, DAY + 1) == [expected]
    assert await hallway.handle(TickEvent(), DAY + 2) == []


async def test_an_adjusted_lamp_keeps_its_light() -> None:
    hallway = await morning()
    await hallway.handle(SensorReportEvent(DOOR, True), DAY)
    adjusted = ManualLightChangeEvent(True, LAMP, frozenset({"brightness"}))
    assert await hallway.handle(adjusted, DAY + 1) == []
    assert await hallway.handle(TickEvent(), DAY + 2) == []


async def test_a_scene_that_does_not_blend_comes_at_once() -> None:
    lamps = {"flurlicht": {"brightness": 85, "color": "#FF914D"}}
    hallway = await morning(
        {f"rooms/{ROOM}/scenes": {"bunt": lamps}, f"rooms/{ROOM}/schedule/day": "bunt"}
    )
    assert await hallway.visit(DAY) == [ApplyScene("bunt", 0.2), TurnOff(3)]


def test_the_phase_must_exist() -> None:
    with pytest.raises(ConfigError) as error:
        parse(edited("ambient", {f"rooms/{ROOM}/wake_up": {"after": "dya", "over": "10m"}}))
    [problem] = error.value.problems
    assert 'rooms.flur.wake_up.after: There is no phase "dya". Did you mean "day"?' in str(problem)


def test_adaptive_light_sets_the_brightness_on_its_own() -> None:
    with pytest.raises(ConfigError) as error:
        parse(edited("adaptive", {"defaults/wake_up": {"after": "day", "over": "10m"}}))
    messages = {problem.message for problem in error.value.problems}
    assert messages == {
        "Adaptive light already sets the brightness. Use either wake_up or adaptive."
    }


def test_a_scene_with_several_lights_is_named() -> None:
    config = example("ambient", {"rooms/wohnzimmer/wake_up": {"after": "evening", "over": "5m"}})
    hints = {hint.path: hint.message for hint in config.hints}
    assert hints["rooms.wohnzimmer.wake_up"] == (
        "abendrot keeps its light. Only scenes with one white light for all lamps brighten slowly."
    )


def test_show_includes_the_ramp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_example(tmp_path, "ambient", WAKE_UP)
    monkeypatch.setattr(sys, "argv", ["circadia", "--config", str(path), "show", ROOM, "--json"])
    main()
    assert json.loads(capsys.readouterr().out)["wake_up"] == {"after": "day", "over": "10m"}
