import asyncio
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from circadia.adapters.journal import JsonLog
from circadia.adapters.mqtt import MqttGateway
from circadia.application import Engine, RoomInbox
from circadia.config import MqttSettings, load
from circadia.domain import (
    ApplyScene,
    ManualLightChangeEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    TurnOff,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.runtime import serve
from circadia.simulation import VirtualClock


async def test_live_plan_reload_waits_for_automation_and_keeps_manual_control(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "circadia.yaml"
    data = load(Path("config/circadia.yaml")).model_dump(mode="json")
    room = "study"
    data["rooms"][room]["timeout"] = 30
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    config = load(path)
    presence = next(iter(config.policies()[room].presence))
    clock = VirtualClock(datetime(2026, 11, 29, 12, tzinfo=UTC), ZoneInfo(config.timezone))
    reloads: asyncio.Queue[str] = asyncio.Queue()
    commands: list[object] = []

    def record(_log: JsonLog, kind: str, _room: str, **fields: object) -> None:
        if kind.startswith("config_reload"):
            reloads.put_nowait(kind)
        if kind == "command":
            commands.append(fields["command"])

    async def idle(*_args: object) -> None:
        await asyncio.Event().wait()

    async def drive(
        _gateway: MqttGateway, engine: Engine, _inbox: RoomInbox, _settings: MqttSettings
    ) -> None:
        await engine.handle(room, ZigbeeBridgeAvailabilityEvent(online=True))
        for sensor in config.rooms[room].sensors:
            await engine.handle(room, SensorAvailabilityEvent(sensor, online=True))
        await engine.handle(room, SensorReportEvent(presence, True, 20))
        assert commands == [ApplyScene("day")]
        await engine.handle(room, ManualLightChangeEvent())

        data["rooms"][room]["schedule"] = {"00:00": "abendrot"}
        data["rooms"][room]["replace_schedule"] = True
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        assert await asyncio.wait_for(reloads.get(), 4) == "config_reload_rejected"

        data["scenes"]["abendrot"] = {"hue_scene_id": "00000000-0000-4000-8000-000000000020"}
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        assert await asyncio.wait_for(reloads.get(), 4) == "config_reloaded"
        await engine.handle(room, TickEvent())
        assert engine.states[room].manual_override and commands == [ApplyScene("day")]

        await engine.handle(room, SensorReportEvent(presence, False))
        clock.seconds = 30
        await engine.handle(room, TickEvent())
        await engine.handle(room, SensorReportEvent(presence, True))
        expected = [ApplyScene("day"), TurnOff(), ApplyScene("abendrot")]
        assert commands == expected

        data["scenes"]["abendrot"]["hue_scene_id"] = "00000000-0000-4000-8000-000000000021"
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        assert await asyncio.wait_for(reloads.get(), 4) == "config_reloaded"
        assert commands == expected
        await engine.handle(room, TickEvent())
        assert commands == [*expected, ApplyScene("abendrot")]

    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    monkeypatch.setattr("circadia.runtime.SystemClock", lambda _zone: clock)
    monkeypatch.setattr(JsonLog, "record", record)
    monkeypatch.setattr(MqttGateway, "run", drive)
    # The test drives the engine itself, without sensors or the deadline checks they carry.
    monkeypatch.setattr("circadia.runtime.follow_zigbee", idle)
    await asyncio.wait_for(serve(config, simulate_lights=True, config_path=path), 14)
    assert commands[-1] == ApplyScene("abendrot")
