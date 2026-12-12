import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Self
from zoneinfo import ZoneInfo

import aiomqtt
import pytest
from pydantic import SecretStr

from circadia.adapters.journal import JsonLog
from circadia.adapters.mqtt import MqttGateway
from circadia.application import Engine, RoomInbox
from circadia.config import MqttSettings, load
from circadia.domain import (
    LightCommand,
    SensorAvailabilityEvent,
    SensorReportEvent,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.simulation import RecordingLights, VirtualClock

CONFIG = load(Path("config/circadia.yaml"))
SETTINGS = MqttSettings(username="test", password=SecretStr("test"))


class _Messages:
    """An incoming queue that stays empty while the connection lasts."""

    def __len__(self) -> int:
        return 0

    def __aiter__(self) -> AsyncIterator[aiomqtt.Message]:
        return self

    async def __anext__(self) -> aiomqtt.Message:
        await asyncio.Event().wait()
        raise StopAsyncIteration


class Broker:
    """Stand in for `aiomqtt.Client`, optionally refusing connections or room states."""

    def __init__(self) -> None:
        self.refuse = False
        self.reject_room_states = False
        self.sessions = 0
        self.published: list[tuple[str, str]] = []
        self.statuses: asyncio.Queue[str] = asyncio.Queue()
        self.rejected = asyncio.Event()
        self.reconnected = asyncio.Event()
        self.disconnected = asyncio.Event()
        self.messages = _Messages()

    def __call__(self, *_args: object, **_options: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
        if self.refuse:
            raise aiomqtt.MqttError("refused")
        self.sessions += 1
        if self.sessions > 1:
            self.reconnected.set()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        self.disconnected.set()

    async def subscribe(self, _topic: str, *, qos: int) -> None:
        assert qos == 1

    async def publish(self, topic: str, payload: str, *, qos: int, retain: bool) -> None:
        assert qos == 1 and retain
        if self.reject_room_states and topic.startswith("circadia/rooms/"):
            self.rejected.set()
            raise aiomqtt.MqttError("no acknowledgement")
        self.published.append((topic, payload))
        if topic == "circadia/status":
            self.statuses.put_nowait(payload)


@pytest.fixture
def broker(monkeypatch: pytest.MonkeyPatch) -> Broker:
    broker = Broker()
    monkeypatch.setattr("circadia.adapters.mqtt.aiomqtt.Client", broker)
    return broker


def service() -> tuple[MqttGateway, Engine, RoomInbox]:
    clock = VirtualClock(datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo(CONFIG.timezone))
    log = JsonLog(clock)
    gateway = MqttGateway(CONFIG, clock, log)
    engine = Engine(
        policies=CONFIG.policies(),
        clock=clock,
        lights=RecordingLights(),
        publisher=gateway,
        journal=log,
    )
    return gateway, engine, RoomInbox(engine)


async def test_reconnects_with_growing_delays(
    broker: Broker, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    broker.refuse = True
    delays: list[float] = []

    async def sleep(seconds: float) -> None:
        delays.append(seconds)
        if len(delays) == 7:
            raise asyncio.CancelledError

    gateway, engine, inbox = service()
    monkeypatch.setattr("circadia.adapters.mqtt.asyncio.sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await gateway.run(engine, inbox, SETTINGS)
    assert delays == [1, 2, 4, 8, 16, 30, 30]
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [record["kind"] for record in records] == ["mqtt_disconnected"] * 7


async def test_initial_publish_failure_keeps_service_offline(broker: Broker) -> None:
    gateway, engine, inbox = service()
    broker.reject_room_states = True
    task = asyncio.create_task(gateway.run(engine, inbox, SETTINGS))
    try:
        async with asyncio.timeout(3):
            await broker.disconnected.wait()
        assert broker.published == [("circadia/status", "offline")]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_failed_publish_reconnects_and_republishes_without_stopping_the_room(
    broker: Broker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    writing = asyncio.Event()
    release = asyncio.Event()

    async def hold_write(_lights: RecordingLights, _room: str, _command: LightCommand) -> None:
        writing.set()
        await release.wait()

    monkeypatch.setattr(RecordingLights, "apply", hold_write)
    gateway, engine, inbox = service()
    sensor = next(iter(CONFIG.rooms["hallway"].sensors))
    await engine.handle("hallway", ZigbeeBridgeAvailabilityEvent(online=True))
    await engine.handle("hallway", SensorAvailabilityEvent(sensor, online=True))
    tasks = [
        asyncio.create_task(inbox.run()),
        asyncio.create_task(gateway.run(engine, inbox, SETTINGS)),
    ]
    try:
        async with asyncio.timeout(8):
            assert await broker.statuses.get() == "online"
            inbox.put("hallway", SensorReportEvent(sensor, active=True))
            await writing.wait()
            broker.reject_room_states = True
            inbox.put("study", ZigbeeBridgeAvailabilityEvent(online=True))
            await broker.rejected.wait()
            broker.reject_room_states = False
            broker.published.clear()
            await broker.reconnected.wait()
            release.set()
            assert await broker.statuses.get() == "offline"
            assert await broker.statuses.get() == "online"
        hallway = [
            json.loads(payload)
            for topic, payload in broker.published
            if topic == "circadia/rooms/hallway/state"
        ]
        assert len(hallway) == 1
        # Zigbee2MQTT arrives on z2mify's own connection, so the sensors stay trusted.
        assert hallway[0]["zigbee_ready"] is True
        assert hallway[0]["occupied"] is True
        assert hallway[0]["scene"] == "day"
        assert broker.published[-1] == ("circadia/status", "online")
        assert broker.sessions == 2
        assert engine.states["hallway"].zigbee_bridge_online
        assert {topic for topic, _ in broker.published} >= {
            f"circadia/rooms/{room}/state" for room in CONFIG.rooms
        }
        assert not tasks[0].done()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    assert broker.published[-1] == ("circadia/status", "offline")
