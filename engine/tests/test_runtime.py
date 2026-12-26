import asyncio
from collections.abc import Callable, Coroutine, Mapping
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from homes import example, write_example

from circadia import runtime
from circadia.adapters.journal import JsonLog
from circadia.adapters.mqtt import MqttGateway
from circadia.adapters.offline import VirtualClock
from circadia.adapters.zigbee import ZigbeeLink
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

ROOM = "study"
CHAIR = "0x0000000000000002"


class OfflineService:
    def __init__(self, path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.path = path
        self.reloads: asyncio.Queue[tuple[str, object]] = asyncio.Queue()
        self.commands: list[object] = []
        config = load(path)
        self.clock = VirtualClock(
            datetime(2026, 11, 29, 12, tzinfo=UTC), ZoneInfo(config.timezone)
        )

        def record(_log: JsonLog, kind: str, _room: str, **fields: object) -> None:
            if kind.startswith("config_reload"):
                self.reloads.put_nowait((kind, fields.get("error")))
            if kind == "command":
                self.commands.append(fields["command"])

        async def idle(*_args: object) -> None:
            await asyncio.Event().wait()

        monkeypatch.setenv("MQTT_USERNAME", "test")
        monkeypatch.setenv("MQTT_PASSWORD", "test")
        monkeypatch.setattr(runtime, "SystemClock", lambda _zone: self.clock)
        monkeypatch.setattr(JsonLog, "record", record)
        monkeypatch.setattr(ZigbeeLink, "run", idle)
        self._monkeypatch = monkeypatch

    async def run(
        self, drive: Callable[[Engine], Coroutine[object, object, None]]
    ) -> None:
        async def run_gateway(
            _gateway: MqttGateway,
            engine: Engine,
            _inbox: RoomInbox,
            _settings: MqttSettings,
        ) -> None:
            await drive(engine)

        self._monkeypatch.setattr(MqttGateway, "run", run_gateway)
        service = serve(load(self.path), simulate_lights=True, path=self.path)
        await asyncio.wait_for(service, 14)

    async def reload(self, entries: Mapping[str, object]) -> tuple[str, object]:
        write_example(self.path.parent, "circadia", entries)
        return await asyncio.wait_for(self.reloads.get(), 4)


async def enter(engine: Engine, room: str, sensor: str) -> None:
    await engine.handle(room, ZigbeeBridgeAvailabilityEvent(online=True))
    for known in engine.policy(room).sensors:
        await engine.handle(room, SensorAvailabilityEvent(known, online=True))
    await engine.handle(room, SensorReportEvent(sensor, active=True, lux=20))


async def test_live_plan_reload_waits_for_automation_and_keeps_manual_control(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    short = {"rooms/study/turn_off_after": "30s"}
    service = OfflineService(write_example(tmp_path, "circadia", short), monkeypatch)
    commands = service.commands

    async def drive(engine: Engine) -> None:
        await enter(engine, ROOM, CHAIR)
        assert commands == [ApplyScene("bright")]
        await engine.handle(ROOM, ManualLightChangeEvent())

        plan = {**short, "rooms/study/schedule": {"06:30": "abendrot", "18:30": "skip"}}
        kind, error = await service.reload(plan)
        assert kind == "config_reload_rejected"
        assert 'rooms.study.schedule.06:30: There is no scene "abendrot".' in str(error)

        scene = "00000000-0000-4000-8000-00000000002{}"
        named = {
            **plan,
            "rooms/study/hue_room": "Study",
            "rooms/study/hue_scenes": {"abendrot": "Abendrot"},
            "ids/hue_rooms/Study": "00000000-0000-4000-8000-000000000010",
        }
        first = {**named, "ids/hue_scenes/Study/Abendrot": scene.format(0)}
        assert await service.reload(first) == ("config_reloaded", None)
        await engine.handle(ROOM, TickEvent())
        assert engine.states[ROOM].manual_override and commands == [
            ApplyScene("bright")
        ]

        await engine.handle(ROOM, SensorReportEvent(CHAIR, active=False))
        service.clock.seconds = 30
        await engine.handle(ROOM, TickEvent())
        await engine.handle(ROOM, SensorReportEvent(CHAIR, active=True))
        expected = [ApplyScene("bright"), TurnOff(), ApplyScene("abendrot")]
        assert commands == expected

        second = {**named, "ids/hue_scenes/Study/Abendrot": scene.format(1)}
        assert await service.reload(second) == ("config_reloaded", None)
        assert commands == expected
        await engine.handle(ROOM, TickEvent())
        assert commands == [*expected, ApplyScene("abendrot")]

    await service.run(drive)
    assert commands[-1] == ApplyScene("abendrot")


async def test_rooms_lamps_and_sensors_change_without_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = OfflineService(write_example(tmp_path, "circadia"), monkeypatch)
    radar = "0x0000000000000009"
    bath = {
        "rooms/bath": {
            "lamps": {"mirror": {"hue": "Bath mirror"}},
            "sensors": {"radar": {"zigbee": "bath radar", "detects": "presence"}},
        },
        "rooms/kitchen": None,
        "ids/hue_lamps/Bath mirror": "00000000-0000-4000-8000-000000000009",
        "ids/zigbee/bath radar": radar,
    }

    async def drive(engine: Engine) -> None:
        kind, _ = await service.reload(bath)
        assert kind == "config_reloaded"
        assert engine.states.keys() == {"hallway", "study", "bath"}
        await enter(engine, "bath", radar)
        assert service.commands == [ApplyScene("bright")]

    await service.run(drive)
    assert service.reloads.empty()


async def test_another_timezone_needs_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = OfflineService(write_example(tmp_path, "circadia"), monkeypatch)
    outcomes: list[tuple[str, object]] = []

    async def drive(_engine: Engine) -> None:
        outcomes.append(await service.reload({"timezone": "UTC"}))

    await service.run(drive)
    assert outcomes == [("config_reload_rejected", "Restart to change the timezone")]


async def test_missing_integrations_leave_the_live_lighting_plan_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime, "FRITZBOX", None)
    monkeypatch.setattr(runtime, "SONOS", None)
    voice_only = {"presence": {"people": {"alex": {}}, "accept_speakers": True}}
    service = OfflineService(
        write_example(tmp_path, "circadia", voice_only), monkeypatch
    )

    async def drive(engine: Engine) -> None:
        rejected = await service.reload(
            {
                "presence": {"devices": ["phone"]},
                "sonos": {"pause_on_leave": ["Kitchen"]},
                "rooms/study": None,
            }
        )
        assert rejected == (
            "config_reload_rejected",
            "Install circadia[fritzbox,sonos] for this configuration.",
        )
        await enter(engine, ROOM, CHAIR)

    await service.run(drive)
    assert service.commands == [ApplyScene("bright")]


@pytest.mark.parametrize(
    "presence",
    [
        pytest.param({"devices": ["phone"]}, id="automation"),
        pytest.param({"people": {"alex": {"devices": ["phone"]}}}, id="profile"),
    ],
)
async def test_phone_tracking_requires_the_router_extra_before_startup(
    monkeypatch: pytest.MonkeyPatch, presence: dict[str, object]
) -> None:
    monkeypatch.setattr(runtime, "FRITZBOX", None)
    config = example("circadia", {"presence": presence})
    with pytest.raises(ValueError, match=r"circadia\[fritzbox\]"):
        await serve(config)


async def test_sonos_discovery_explains_the_missing_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runtime, "SONOS", None)
    with pytest.raises(ValueError, match=r"circadia\[sonos\]"):
        await runtime.sonos_rooms(None)


async def test_sonos_control_requires_the_extra_even_without_speakers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runtime, "SONOS", None)
    with pytest.raises(ValueError, match=r"circadia\[sonos\]"):
        await serve(example("circadia"), control_sonos=True)


async def test_pause_on_leave_reports_only_the_missing_sonos_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runtime, "SONOS", None)
    config = example(
        "circadia",
        {
            "presence": {"devices": ["phone"]},
            "sonos": {"pause_on_leave": ["Kitchen"]},
        },
    )
    with pytest.raises(ValueError, match=r"circadia\[sonos\]"):
        await serve(config, simulate_lights=True)
