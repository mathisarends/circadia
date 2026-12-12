import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2
import pytest
from hueify import Hueify

from circadia.adapters.hue import HueLights
from circadia.adapters.journal import JsonLog
from circadia.adapters.room_api import state_payload
from circadia.application import Engine, LightUnavailable
from circadia.config import Config, parse_config
from circadia.domain import (
    ApplyScene,
    LightAvailabilityEvent,
    ManualLightChangeEvent,
    ModeEvent,
    RestoreManual,
    ResumeAutomaticScenesEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.replay import replay
from circadia.simulation import NoPublisher, RecordingLights, VirtualClock

PLAN = Path("config/zones.yaml").read_text(encoding="utf-8")
HOME = parse_config(PLAN)
ROOM = "wohnzimmer"
SOFA = HOME.devices["sofa"].ieee
TABLE = HOME.devices["esstisch"].ieee
FLOOR, PENDANT, CEILING, WALL = map(str, HOME.lights_for(ROOM))
START = datetime.fromisoformat("2026-12-12T20:00:00+01:00")


async def ready(config: Config = HOME) -> tuple[Engine, VirtualClock, RecordingLights]:
    clock = VirtualClock(START, ZoneInfo(config.timezone))
    lights = RecordingLights()
    engine = Engine(config.policies(), clock, lights, NoPublisher(), JsonLog(clock))
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(True))
    for sensor in config.sensors_for(ROOM):
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, True))
    return engine, clock, lights


def rules(engine: Engine, clock: VirtualClock) -> dict[str, str]:
    state = state_payload(
        engine.states[ROOM],
        policy=engine.policy(ROOM),
        zigbee_is_ready=True,
        observed=clock.local(),
        elapsed=clock.seconds,
    )
    return {key: value["rule"] for key, value in state["lamp_rules"].items()}


async def test_two_occupants_share_a_light_and_release_their_own_lamps(
    capsys: pytest.CaptureFixture[str],
) -> None:
    await replay(HOME, Path("examples/zones.jsonl"), START)
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    timeline = [
        (item["at"][14:19], item["command"]) for item in lines if item.get("kind") == "command"
    ]
    assert [at for at, _ in timeline] == ["00:01", "00:11", "00:15", "00:25", "01:10"]
    first, sofa, both, again, off = [cmd for _, cmd in timeline]
    assert first == {"action": "apply_scene", "scene": "evening", "transition_seconds": 0.5}
    assert sofa["only"] == sorted([FLOOR, CEILING])
    assert sofa["zones"][CEILING] == {"rule": "sofa.lesen", "scene": "leselicht"}
    assert both["only"] == sorted([PENDANT, CEILING])
    assert both["zones"][CEILING]["rule"] == "tisch.essen"
    assert both["zones"][FLOOR]["rule"] == "sofa.lesen"
    assert again["only"] == both["only"] and again["protected"] == [FLOOR]
    assert again["zones"][CEILING]["rule"] == "sofa.lesen"
    assert PENDANT not in again["zones"] and WALL not in both["zones"]
    assert off == {"action": "turn_off", "scene": None, "transition_seconds": 3}


async def test_manual_lamp_wins_over_mode_then_dwell_and_phase_resume() -> None:
    engine, clock, lights = await ready()
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    clock.seconds = 10
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock) == {
        FLOOR: "sofa.lesen",
        CEILING: "sofa.lesen",
        PENDANT: "schedule",
        WALL: "schedule",
    }
    await engine.handle(ROOM, ManualLightChangeEvent(True, FLOOR, frozenset({"brightness"})))
    await engine.handle(ROOM, ModeEvent("movie"))
    assert lights.commands[-1] == (ROOM, ApplyScene("kino", 0.5, frozenset({FLOOR})))
    assert rules(engine, clock)[FLOOR] == "manual"
    assert rules(engine, clock)[CEILING] == "mode.movie"
    await engine.handle(ROOM, ModeEvent(None))
    assert rules(engine, clock)[CEILING] == "sofa.lesen"
    await engine.handle(ROOM, ResumeAutomaticScenesEvent())
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock)[FLOOR] == "sofa.lesen"
    clock.seconds = 3 * 3600
    await engine.handle(ROOM, TickEvent())
    assert lights.commands[-1] == (ROOM, ApplyScene("night", 300))
    assert set(rules(engine, clock).values()) == {"schedule"}


async def test_daylight_manual_off_and_failed_write_never_claim_zone_success() -> None:
    engine, clock, lights = await ready()
    await engine.handle(ROOM, SensorReportEvent(TABLE, True, 900))
    await engine.handle(ROOM, TickEvent())
    assert not lights.commands and rules(engine, clock)[CEILING] == "daylight"
    lights.available = False
    await engine.handle(ROOM, SensorReportEvent(TABLE, True, 10))
    assert rules(engine, clock)[CEILING] == "light_retry"
    lights.available = True
    clock.seconds = 5
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock)[CEILING] == "tisch.essen"
    await engine.handle(ROOM, ManualLightChangeEvent(False, PENDANT, frozenset({"power"})))
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    clock.seconds = 30
    await engine.handle(ROOM, TickEvent())
    assert len(lights.commands) == 1 and set(rules(engine, clock).values()) == {"manual_off"}


async def test_manual_light_in_daylight_recovers_without_lighting_its_neighbours() -> None:
    engine, clock, lights = await ready()
    await engine.handle(ROOM, SensorReportEvent(TABLE, True, 900))
    await engine.handle(ROOM, ManualLightChangeEvent(True, FLOOR, frozenset({"power"})))
    await engine.handle(ROOM, TickEvent())
    assert not lights.commands and rules(engine, clock)[WALL] == "no_scene"
    await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, False))
    await engine.handle(ROOM, LightAvailabilityEvent(FLOOR, True))
    clock.seconds = 5
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, TickEvent())
    assert lights.commands == [(ROOM, RestoreManual(frozenset({FLOOR}), 0.5))]


async def test_reloading_an_active_recipe_and_removing_a_zone_respects_a_manual_lamp() -> None:
    engine, clock, lights = await ready()
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    clock.seconds = 10
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, ManualLightChangeEvent(True, FLOOR, frozenset({"brightness"})))
    edited = parse_config(PLAN.replace("brightness: 10", "brightness: 30"))
    engine.update_policies(edited.policies(), changed_scenes={"leselicht"})
    await engine.handle(ROOM, TickEvent())
    edited_command = lights.commands[-1][1]
    assert isinstance(edited_command, ApplyScene) and edited_command.protected == {FLOOR}
    data = edited.model_dump()
    data["rooms"][ROOM]["zones"].pop("sofa")
    removed = Config.model_validate(data)
    assert HOME.can_reload_plan_from(removed)
    engine.update_policies(removed.policies(), changed_scenes=set())
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock)[CEILING] == "schedule"
    assert rules(engine, clock)[FLOOR] == "manual"
    released = lights.commands[-1][1]
    assert isinstance(released, ApplyScene) and released.protected == {FLOOR}


async def test_solar_phase_is_independent_of_room_schedule_at_midnight() -> None:
    source = PLAN.replace('evening: "18:00", night: "23:00"', 'evening: sunset, night: "01:00"')
    config = parse_config(source + "\nlocation: {latitude: 52.52, longitude: 13.405}\n")
    engine, clock, _ = await ready(config)
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    clock.seconds = 4 * 3600
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock)[FLOOR] == "sofa.lesen"
    clock.seconds += 3600
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock)[FLOOR] == "schedule"


async def test_zone_dwell_restarts_after_outage_and_empty_visits() -> None:
    engine, clock, lights = await ready()
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    clock.seconds = 20
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(False))
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(True))
    for sensor in (SOFA, TABLE):
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, True))
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    assert rules(engine, clock)[FLOOR] == "schedule"
    clock.seconds += 10
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock)[FLOOR] == "sofa.lesen"
    for sensor in (SOFA, TABLE):
        await engine.handle(ROOM, SensorReportEvent(sensor, False))
    clock.seconds += 30
    await engine.handle(ROOM, TickEvent())
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    assert lights.commands[-1] == (ROOM, ApplyScene("evening", 0.5))


async def test_motion_zone_expires_independently_while_other_zone_remains_occupied() -> None:
    config = parse_config(
        PLAN.replace("presence: [sofa, esstisch]", "presence: [sofa]\n    motion: [esstisch]")
    )
    engine, clock, _ = await ready(config)
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    await engine.handle(ROOM, SensorReportEvent(TABLE, True))
    clock.seconds = 20
    await engine.handle(ROOM, SensorReportEvent(TABLE, True))
    clock.seconds = 49
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock)[CEILING] == "tisch.essen"
    clock.seconds += 1
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock)[CEILING] == "sofa.lesen"


@pytest.mark.parametrize(
    ("before", "after", "error"),
    [
        ("sensors: [sofa]", "sensors: [missing]", "unknown sensor"),
        ("sensors: [sofa]", "sensors: [sofa, sofa]", "distinct motion"),
        ("lights: [pendel, decke]", "lights: [wand, unknown]", "distinct named"),
        ("priority: 20", "priority: 10", "same priority"),
        ("phases: [evening]", "phases: [dusk]", "unknown phases"),
        ("scene: leselicht", "scene: fehlt", "preset or lamp recipe"),
        ("scene: tischlicht", "scene: leselicht", "covering its zone"),
        ("after: 10s", "after: -1", "greater than or equal to 0"),
    ],
)
def test_invalid_or_ambiguous_rules_fail_validation(before: str, after: str, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        parse_config(PLAN.replace(before, after))


async def test_disjoint_phases_can_share_priority_even_with_the_same_baseline() -> None:
    source = PLAN.replace("priority: 20", "priority: 10, phases: [night]")
    config = parse_config(source.replace("    modes:", "    scenes: {night: evening}\n    modes:"))
    engine, clock, _ = await ready(config)
    for sensor in (SOFA, TABLE):
        await engine.handle(ROOM, SensorReportEvent(sensor, True))
    clock.seconds = 15
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock)[CEILING] == "sofa.lesen"
    clock.seconds = 3 * 3600
    await engine.handle(ROOM, TickEvent())
    assert rules(engine, clock)[CEILING] == "tisch.essen"
    assert rules(engine, clock)[FLOOR] == "schedule"


async def test_zone_writes_only_changed_lamps_and_restores_the_baseline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, clock, lights = await ready()
    writes: dict[str, dict[str, object]] = {}

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        key = request.url.path.split("/")[-1]
        writes[key] = json.loads(request.content)
        return httpx2.Response(
            200, json={"data": [{"rid": key, "rtype": "light"}], "errors": []}, request=request
        )

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        monkeypatch.setattr(type(hue.events), "connected", True)
        monkeypatch.setattr(httpx2.AsyncClient, "send", send)
        lamps = HueLights(hue, HOME, clock)
        await engine.handle(ROOM, SensorReportEvent(SOFA, True))
        clock.seconds = 10
        await engine.handle(ROOM, TickEvent())
        await lamps.apply(*lights.commands[-1])
        assert set(writes) == {FLOOR, CEILING}
        assert writes[FLOOR]["dimming"] == {"brightness": 55}
        writes.clear()
        await engine.handle(ROOM, SensorReportEvent(TABLE, True))
        await lamps.apply(*lights.commands[-1])
        assert set(writes) == {PENDANT, CEILING}
        assert writes[CEILING]["dimming"] == {"brightness": 65}
        writes.clear()
        await engine.handle(ROOM, SensorReportEvent(TABLE, False))
        await lamps.apply(*lights.commands[-1])
        assert set(writes) == {PENDANT, CEILING}
        assert writes[PENDANT]["on"] == {"on": False}
        assert writes[CEILING]["dimming"] == {"brightness": 10}


@pytest.mark.parametrize("partial", [False, True])
async def test_native_baseline_covers_zone_lights_without_recalling_over_a_winner(
    monkeypatch: pytest.MonkeyPatch, partial: bool
) -> None:
    data = HOME.model_dump()
    scene_id = "00000000-0000-4000-8000-000000000020"
    data["scenes"]["evening"] = {"hue_scene_id": scene_id}
    config = Config.model_validate(data)
    engine, clock, lights = await ready(config)
    await engine.handle(ROOM, SensorReportEvent(TABLE, True))
    writes: dict[str, dict[str, object]] = {}

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        key = request.url.path.split("/")[-1]
        if request.method == "GET":
            resource = {
                "id": scene_id,
                "metadata": {"name": "Evening"},
                "group": {"rid": scene_id, "rtype": "room"},
                "actions": [
                    {
                        "target": {"rid": lamp, "rtype": "light"},
                        "action": {"on": {"on": True}, "dimming": {"brightness": 20}},
                    }
                    for lamp in (WALL, FLOOR, PENDANT, CEILING)
                    if not partial or lamp != CEILING
                ],
            }
        else:
            writes[key] = json.loads(request.content)
            resource = {"rid": key, "rtype": "light"}
        return httpx2.Response(200, json={"data": [resource], "errors": []}, request=request)

    async with Hueify(bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture") as hue:
        monkeypatch.setattr(type(hue.events), "connected", True)
        monkeypatch.setattr(httpx2.AsyncClient, "send", send)
        lamps = HueLights(hue, config, clock)
        if partial:
            with pytest.raises(LightUnavailable, match="zone lights"):
                await lamps.apply(*lights.commands[-1])
            assert not writes
        else:
            await lamps.apply(*lights.commands[-1])
            assert set(writes) == {FLOOR, PENDANT, CEILING, WALL}
            assert writes[FLOOR]["dimming"] == {"brightness": 20}
            assert writes[CEILING]["dimming"] == {"brightness": 65}
