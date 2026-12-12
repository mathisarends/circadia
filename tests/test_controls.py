import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from circadia.adapters.journal import JsonLog
from circadia.adapters.room_api import RequestDecoder, state_payload
from circadia.application import Engine
from circadia.config import Config, parse_config
from circadia.domain import (
    ApplyScene,
    ContextEvent,
    ModeEvent,
    OffRequestedEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    TurnOff,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.replay import replay
from circadia.simulation import NoPublisher, RecordingLights, VirtualClock

PLAN = Path("config/adaptive.yaml").read_text(encoding="utf-8")
HOME = parse_config(PLAN)
ROOM = "studio"
SOFA = HOME.devices["sofa"].ieee
START = datetime.fromisoformat("2026-12-12T20:00:00+01:00")
PLAY = ContextEvent("tv", "playing")


async def ready(config: Config = HOME) -> tuple[Engine, VirtualClock, RecordingLights]:
    clock = VirtualClock(START, ZoneInfo(config.timezone))
    lamps = RecordingLights()
    engine = Engine(config.policies(), clock, lamps, NoPublisher(), JsonLog(clock))
    await engine.handle(ROOM, ZigbeeBridgeAvailabilityEvent(True))
    for sensor in config.sensors_for(ROOM):
        await engine.handle(ROOM, SensorAvailabilityEvent(sensor, True))
    return engine, clock, lamps


@pytest.mark.parametrize(
    ("old", "bad"),
    [
        ("playing: movie", "playing: missing"),
        ("ttl: 30s", "ttl: 3s"),
    ],
)
def test_bad_rules_are_rejected(old: str, bad: str) -> None:
    with pytest.raises(ValueError):
        parse_config(PLAN.replace(old, bad))


def test_only_configured_live_signals_are_accepted() -> None:
    decoder = RequestDecoder(HOME)
    topic = "circadia/rooms/studio/intent"
    data = b'{"action":"context","source":"tv","state":"playing"}'
    assert decoder.decode(topic, data, True) == []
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
        (r["at"][14:19], r["command"]["scene"]) for r in records if r.get("kind") == "command"
    ] == [
        ("00:01", "evening"),
        ("00:08", "cinema"),
        ("00:18", "evening"),
        ("00:28", "cinema"),
        ("00:55", "evening"),
        ("01:00", "night"),
        ("01:35", None),
        ("01:40", "evening"),
    ]


async def test_precedence_renewal_expiry_and_manual_off() -> None:
    engine, clock, lamps = await ready()
    await engine.handle(ROOM, ContextEvent("computer", "active"))
    await engine.handle(ROOM, PLAY)
    clock.seconds = 2
    await engine.handle(ROOM, PLAY)
    assert not lamps.commands
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    assert lamps.commands == [(ROOM, ApplyScene("day", 0.5))]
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


async def test_daylight_reload_preserves_tv_and_rebinding_ends_it() -> None:
    engine, clock, lamps = await ready()
    await engine.handle(ROOM, SensorReportEvent(SOFA, True))
    await engine.handle(ROOM, PLAY)
    clock.seconds = 3
    await engine.handle(ROOM, TickEvent())
    tuned = PLAN.replace("below_lux: 150", "below_lux: 130, hysteresis_lux: 15")
    engine.update_policies(parse_config(tuned).policies(), changed_scenes=set())
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.mode == "movie"
    assert lamps.commands[-1] == (ROOM, ApplyScene("cinema", 0.5))
    changed = parse_config(tuned.replace("playing: movie", "playing: work"))
    engine.update_policies(changed.policies(), changed_scenes=set())
    await engine.handle(ROOM, TickEvent())
    assert engine.states[ROOM].context.mode is None
    assert engine.states[ROOM].applied_scene == "evening"
