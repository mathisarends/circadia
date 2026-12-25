import json
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2
import pytest
from homes import edited, example
from hue_bridge import FakeBridge
from hueify import Hue

from circadia.adapters.hue import HueLights
from circadia.adapters.journal import JsonLog
from circadia.adapters.offline import NoPublisher, RecordingLights, VirtualClock
from circadia.adapters.room_api import RequestDecoder, state_payload
from circadia.application import Engine
from circadia.config import Config, ConfigError, parse
from circadia.domain import (
    ApplyScene,
    ContextEvent,
    Levels,
    ManualLightChangeEvent,
    ModeEvent,
    OffRequestedEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    TurnOff,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.replay import replay

HOME = example("adaptive")
ROOM = "studio"
SOFA = HOME.rooms[ROOM].settings.sensors["sofa"].zigbee
WINDOW = HOME.rooms[ROOM].settings.sensors["window"].zigbee
LAMPS = {name: str(lamp.hue) for name, lamp in HOME.rooms[ROOM].settings.lamps.items()}
DOOR = "0x0000000000000003"
START = datetime.fromisoformat("2026-12-12T20:00:00+01:00")
PLAY = ContextEvent("tv", "playing")


async def ready(config: Config = HOME) -> tuple[Engine, VirtualClock, RecordingLights]:
    clock = VirtualClock(START, ZoneInfo(config.timezone))
    lamps = RecordingLights()
    engine = Engine(config.policies(), clock, lamps, NoPublisher(), JsonLog(clock))
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(online=True))
    for sensor in config.sensors_for(ROOM):
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, online=True))
    return engine, clock, lamps


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        (
            {"sensors/window": None},
            "needs a sensor in studio that cannot see the lamps",
        ),
        (
            {"daylight_from": "sofa"},
            "needs a sensor in studio that cannot see the lamps",
        ),
        ({"bright_above_lux": None}, "needs bright_above_lux in studio"),
        ({"bright_above_lux": 5}, "above adaptive_step_lux"),
        ({"adaptive/dark/brightness": 20}, "dark must be at least as bright"),
        ({"adaptive/dark/warmth": 10}, "as warm as bright"),
        ({"adaptive/bright/brightness": 0}, "needs warmth and a brightness above 0"),
        ({"adaptive/interval": "1s"}, "an interval of at least 2s"),
        ({"adaptive/phases/dawn": {}}, "adaptive.phases.dawn"),
    ],
)
def test_bad_adaptive_light_is_rejected(
    entries: dict[str, object], message: str
) -> None:
    text = edited(
        "adaptive", {f"rooms/{ROOM}/{path}": value for path, value in entries.items()}
    )
    with pytest.raises(ConfigError, match=message):
        parse(text)


def test_only_configured_live_signals_are_accepted() -> None:
    decoder = RequestDecoder(HOME)
    topic = "circadia/rooms/studio/intent"
    data = b'{"action":"context","source":"tv","state":"playing"}'
    assert decoder.decode(topic, data, retained=True) == []
    assert decoder.decode(topic, data) == [(ROOM, PLAY)]
    for invalid in [
        data.replace(b"playing", b"unknown"),
        data.replace(b"tv", b"projector"),
        data.replace(b"context", b"off"),
        data[:-1] + b',"mode":"work"}',
    ]:
        with pytest.raises(ValueError):
            decoder.decode(topic, invalid)


async def test_playback_short_pause_disconnect_and_next_visit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    await replay(HOME, Path("examples/context.jsonl"), START)
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [
        (r["at"][14:19], r["command"]["scene"])
        for r in records
        if r.get("kind") == "command"
    ] == [
        ("00:01", "cosy"),
        ("00:08", "cinema"),
        ("00:18", "cosy"),
        ("00:28", "cinema"),
        ("00:55", "cosy"),
        ("01:00", "dim"),
        ("01:35", None),
        ("01:40", "cosy"),
    ]


async def test_precedence_renewal_expiry_and_manual_off() -> None:
    engine, clock, lamps = await ready()
    await engine.handle(ROOM, ContextEvent("computer", "active"))
    await engine.handle(ROOM, PLAY)
    clock.seconds = 2
    await engine.handle(ROOM, PLAY)
    assert not lamps.commands
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    assert lamps.commands == [(ROOM, ApplyScene("bright", 0.5))]
    clock.seconds = 3
    await engine.handle(ROOM, TickEvent())
    payload = state_payload(
        engine.states[ROOM],
        policy=engine.policy(ROOM),
        zigbee_is_ready=True,
        observed=clock.local(),
        elapsed=clock.seconds,
    )
    assert payload["mode_source"] == "tv" and payload["mode"] == "movie"
    assert payload["mode_expires_at"] == "2026-12-12T20:00:32+01:00"
    clock.seconds = 32
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.mode == "work"
    await engine.handle(ROOM, ModeEvent("sleep"))
    await engine.handle(ROOM, PLAY)
    clock.seconds = 36
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.mode == "sleep"
    await engine.handle(ROOM, ModeEvent(None))
    await engine.handle(ROOM, OffRequestedEvent())
    await engine.handle(ROOM, PLAY)
    clock.seconds = 40
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, TurnOff())
    assert engine.states[ROOM].context.mode == "movie"
    restarted, later, _ = await ready()
    later.seconds = 61
    await restarted.handle(ROOM, ContextEvent("tv", "playing", received_at=20))
    assert restarted.states[ROOM].context.mode is None


async def test_seated_visitor_clouds_blinds_and_sensor_loss(
    capsys: pytest.CaptureFixture[str],
) -> None:
    await replay(HOME, Path("examples/daylight.jsonl"), START)
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    writes = [r for r in records if r.get("kind") == "command"]
    assert [r["at"][14:19] for r in writes] == [
        "00:01",
        "00:14",
        "00:24",
        "00:34",
        "00:44",
        "01:30",
        "01:40",
        "01:50",
    ]
    values = [r["command"] for r in writes]
    assert values[0]["brightness"] == 46 < values[1]["brightness"]
    assert values[4]["brightness"] < values[5]["brightness"] < values[-1]["brightness"]
    assert values[4]["protected"] == [LAMPS["reading"]]
    for previous, current in pairwise(values):
        assert abs(current["brightness"] - previous["brightness"]) <= 5
        assert abs(current["kelvin"] - previous["kelvin"]) <= 150
        assert 10 <= current["brightness"] <= 55 and 2200 <= current["kelvin"] <= 3000


async def test_stale_and_out_of_order_samples_do_not_drive_lamps_or_retries() -> None:
    engine, clock, lamps = await ready()
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=20))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    clock.seconds = 5
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=200))
    clock.seconds = 7
    await engine.handle(
        ROOM, SensorReportEvent(WINDOW, active=None, lux=0, lux_age_seconds=5)
    )
    clock.seconds = 11
    lamps.available = False
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.control.applied == Levels(50.5, 2278)
    lamps.available = True
    clock.seconds = 16
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.control.applied == Levels(45.5, 2428)
    clock.seconds = 56
    await engine.handle(
        ROOM, SensorReportEvent(WINDOW, active=None, lux=0, lux_age_seconds=50)
    )
    await engine.handle(ROOM, TickEvent())
    assert len(lamps.commands) == 2
    await engine.handle(ROOM, ManualLightChangeEvent(on=False))
    clock.seconds = 70
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=0))
    assert len(lamps.commands) == 2


async def test_silent_sensor_after_opened_blinds_still_reaches_its_target() -> None:
    engine, clock, lamps = await ready(
        example("adaptive", {f"rooms/{ROOM}/max_age": "5m"})
    )
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=40))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    clock.seconds = 28
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=40))
    clock.seconds = 30
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=280))
    for second in range(31, 300):
        clock.seconds = second
        await engine.handle(ROOM, TickEvent())
    levels = [
        command.levels
        for _, command in lamps.commands
        if isinstance(command, ApplyScene)
    ]
    assert levels[0] == Levels(46, 2357)
    assert levels[-1] == Levels(10, 2995)
    assert len(levels) == 9
    for previous, current in pairwise(levels):
        assert (
            previous and current and 0 < previous.brightness - current.brightness <= 5
        )


async def test_reloaded_adaptive_settings_continue_from_confirmed_levels() -> None:
    engine, clock, lamps = await ready()
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=140))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    assert engine.states[ROOM].context.control.applied == Levels(23.5, 2756)
    clock.seconds = 20
    adaptive = f"rooms/{ROOM}/adaptive"
    slower = {f"{adaptive}/interval": "12s"}
    engine.update_policies(example("adaptive", slower).policies(), changed_scenes={})
    await engine.handle(ROOM, TickEvent())
    assert len(lamps.commands) == 1
    dimmer = {**slower, f"{adaptive}/phases/evening/dark/brightness": 20}
    engine.update_policies(example("adaptive", dimmer).policies(), changed_scenes={})
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.control.applied == Levels(18.5, 2756)
    plain = example("adaptive", {adaptive: None})
    engine.update_policies(plain.policies(), changed_scenes={})
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.control.applied is None
    assert lamps.commands[-1] == (ROOM, ApplyScene("cosy", 10))


async def test_replaced_daylight_sensor_holds_levels_until_its_first_reading() -> None:
    def lit_by(sensor: str) -> Config:
        home = {
            f"rooms/{ROOM}/sensors/door": {
                "zigbee": "studio door",
                "detects": "daylight",
            },
            f"rooms/{ROOM}/daylight_from": sensor,
            "ids/zigbee/studio door": DOOR,
        }
        return example("adaptive", home)

    engine, clock, lamps = await ready(lit_by("window"))
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=140))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    engine.update_policies(lit_by("door").policies(), changed_scenes={})
    clock.seconds = 11
    await engine.handle(ROOM, TickEvent())
    assert len(lamps.commands) == 1
    await engine.handle(ROOM, SensorReportEvent(DOOR, active=None, lux=0))
    assert engine.states[ROOM].context.control.applied == Levels(28.5, 2606)


async def test_daylight_reload_preserves_tv_and_rebinding_ends_it() -> None:
    engine, clock, lamps = await ready()
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    await engine.handle(ROOM, PLAY)
    clock.seconds = 3
    await engine.handle(ROOM, TickEvent())
    tuned = {f"rooms/{ROOM}/dark_below_lux": 130, f"rooms/{ROOM}/hysteresis_lux": 15}
    engine.update_policies(example("adaptive", tuned).policies(), changed_scenes={})
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.mode == "movie"
    assert lamps.commands[-1] == (ROOM, ApplyScene("cinema", 0.5))
    playing = {f"rooms/{ROOM}/contexts/tv/states/playing": "work"}
    changed = example("adaptive", {**tuned, **playing})
    engine.update_policies(changed.policies(), changed_scenes={})
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.mode is None
    assert engine.states[ROOM].applied_scene == "cosy"


async def test_dusk_lights_a_seated_occupant_without_new_activity() -> None:
    engine, clock, lamps = await ready()
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=300))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    assert not lamps.commands
    clock.seconds = 40
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=90))
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].light_on is True
    assert engine.states[ROOM].context.control.applied is not None
    assert len(lamps.commands) == 1


async def test_adaptive_updates_leave_active_zone_and_held_lamp_alone() -> None:
    config = example(
        "adaptive",
        {
            f"rooms/{ROOM}/spots": ["lounge"],
            f"rooms/{ROOM}/sensors/sofa/spot": "lounge",
            f"rooms/{ROOM}/lamps/reading/spot": "lounge",
            f"rooms/{ROOM}/rules": [{"at": "lounge", "scene": "bright", "after": "8s"}],
        },
    )
    engine, clock, lamps = await ready(config)
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=20))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    clock.seconds = 8
    await engine.handle(ROOM, TickEvent())
    zone = lamps.commands[-1][1]
    reading, desk = LAMPS["reading"], LAMPS["desk"]
    assert isinstance(zone, ApplyScene) and zone.only == {reading}
    await engine.handle(
        ROOM,
        ManualLightChangeEvent(
            on=True, light=desk, properties=frozenset({"brightness"})
        ),
    )
    clock.seconds = 10
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=200))
    clock.seconds = 12
    await engine.handle(ROOM, TickEvent())
    adjusted = lamps.commands[-1][1]
    assert isinstance(adjusted, ApplyScene) and adjusted.levels != zone.levels
    assert reading not in adjusted.only and adjusted.protected == {desk}
    assert adjusted.zones == zone.zones


async def test_stale_data_at_night_respects_new_bounds_and_fade() -> None:
    engine, clock, lamps = await ready()
    await engine.handle(ROOM, SensorReportEvent(WINDOW, active=None, lux=10))
    await engine.handle(ROOM, SensorReportEvent(SOFA, active=True))
    clock.seconds = 3 * 3600
    await engine.handle(ROOM, TickEvent())
    assert lamps.commands[-1] == (ROOM, ApplyScene("dim", 10, levels=Levels(10, 2198)))


async def test_inventory_limits_are_applied_per_lamp() -> None:
    bridge = FakeBridge()
    keys = list(map(str, HOME.lights_for(ROOM)))
    rows = bridge.inventory["light"]
    for key in keys:
        rows.append(
            {
                "id": key,
                "owner": {"rid": key, "rtype": "device"},
                "metadata": {"name": "fixture"},
                "on": {"on": True},
            }
        )
    rows[0]["dimming"] = {"brightness": 40, "min_dim_level": 15}
    rows[0]["color_temperature"] = {
        "mirek": 300,
        "mirek_schema": {"mirek_minimum": 200, "mirek_maximum": 400},
    }
    rows[1]["dimming"] = {"brightness": 40}
    clock = VirtualClock(START, ZoneInfo(HOME.timezone))
    async with bridge.follow(HOME, clock, lambda *_: None) as lights:
        await lights.apply(ROOM, ApplyScene("bright", levels=Levels(5, 2000)))
    writes = dict(bridge.writes)
    assert writes[keys[0]]["color_temperature"] == {"mirek": 400}
    assert writes[keys[0]]["dimming"] == {"brightness": 15}
    assert writes[keys[1]]["dimming"] == {"brightness": 5}
    assert "color_temperature" not in writes[keys[1]]
    assert "dimming" not in writes[keys[2]]


async def test_hue_adapts_white_only_when_supported_and_keeps_color_and_power(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    writes: dict[str, dict[str, object]] = {}

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        lamp = request.url.path.split("/")[-1]
        writes[lamp] = json.loads(request.content)
        return httpx2.Response(
            200,
            json={"data": [{"rid": lamp, "rtype": "light"}], "errors": []},
            request=request,
        )

    async with Hue(
        bridge_ip="127.0.0.1", app_key="test-application-key-for-fixture"
    ) as hue:
        monkeypatch.setattr(httpx2.AsyncClient, "send", send)
        monkeypatch.setattr(type(hue.events), "connected", True)
        lights = HueLights(hue, HOME, VirtualClock(START, ZoneInfo(HOME.timezone)))
        await lights.apply(ROOM, ApplyScene("cosy", levels=Levels(40, 2500)))
    reading, strip, pendant, desk = [writes[str(key)] for key in HOME.lights_for(ROOM)]
    assert reading["color_temperature"] == {"mirek": 400}
    assert "color" in strip and "color_temperature" not in strip
    assert "color_temperature" not in desk and desk["dimming"] == {"brightness": 40}
    assert pendant["on"] == {"on": False} and "dimming" not in pendant
