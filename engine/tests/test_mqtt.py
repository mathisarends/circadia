import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Self
from zoneinfo import ZoneInfo

import aiomqtt
import pytest
from homes import example
from pydantic import SecretStr

from circadia.adapters import mqtt
from circadia.adapters.journal import JsonLog
from circadia.adapters.mqtt import MqttGateway
from circadia.adapters.offline import RecordingLights, VirtualClock
from circadia.application import Engine, RoomInbox
from circadia.config import MqttSettings, load
from circadia.domain import ZigbeeBridgeAvailabilityEvent

CONFIG = load(Path("config/circadia.yml"))
SETTINGS = MqttSettings(username="test", password=SecretStr("test"))


class _Messages:
    def __init__(self) -> None:
        self.pending: asyncio.Queue[aiomqtt.Message] = asyncio.Queue()

    def __len__(self) -> int:
        return self.pending.qsize()

    def __aiter__(self) -> AsyncIterator[aiomqtt.Message]:
        return self

    async def __anext__(self) -> aiomqtt.Message:
        return await self.pending.get()

    def deliver(self, topic: str, payload: str, *, retained: bool) -> None:
        self.pending.put_nowait(
            aiomqtt.Message(topic, payload.encode(), 1, retained, 1, None)
        )


class Broker:
    def __init__(self) -> None:
        self.refuse = False
        self.reject_room_states = False
        self.reject_offline = False
        self.sessions = 0
        self.published: list[tuple[str, str]] = []
        self.statuses: asyncio.Queue[str] = asyncio.Queue()
        self.rejected = asyncio.Event()
        self.messages = _Messages()
        self.echo = True

    def __call__(self, *_args: object, **_options: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
        if self.refuse:
            raise aiomqtt.MqttError("refused")
        self.sessions += 1
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def subscribe(self, _topic: str, *, qos: int) -> None:
        assert qos == 1

    async def publish(
        self, topic: str, payload: str, *, qos: int, retain: bool
    ) -> None:
        assert qos == 1
        if topic == "circadia/v1/sync":
            assert not retain
            self.messages.deliver(topic, payload, retained=True)
            self.messages.deliver(topic, "previous", retained=False)
            if self.echo:
                self.messages.deliver(topic, payload, retained=False)
            return
        assert retain
        if self.reject_room_states and topic.startswith("circadia/rooms/"):
            self.rejected.set()
            raise aiomqtt.MqttError("no acknowledgement")
        if self.reject_offline and payload == "offline":
            raise aiomqtt.MqttError("not connected")
        self.published.append((topic, payload))
        if topic == "circadia/status":
            self.statuses.put_nowait(payload)


@pytest.fixture
def broker(monkeypatch: pytest.MonkeyPatch) -> Broker:
    broker = Broker()
    monkeypatch.setattr(aiomqtt, "Client", broker)
    return broker


@asynccontextmanager
async def running(
    *jobs: Coroutine[object, object, object],
) -> AsyncGenerator[list[asyncio.Task[object]]]:
    tasks = [asyncio.create_task(job) for job in jobs]
    try:
        yield tasks
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def service() -> tuple[MqttGateway, Engine, RoomInbox]:
    clock = VirtualClock(
        datetime(2026, 1, 1, 12, tzinfo=UTC), ZoneInfo(CONFIG.timezone)
    )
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
    monkeypatch.setattr(asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await gateway.run(engine, inbox, SETTINGS)
    assert delays == [1, 2, 4, 8, 16, 30, 30]
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [record["kind"] for record in records] == ["mqtt_disconnected"] * 7


async def test_stays_offline_until_every_room_state_is_published(
    broker: Broker,
) -> None:
    gateway, engine, inbox = service()
    broker.reject_room_states = True
    async with running(gateway.run(engine, inbox, SETTINGS)):
        async with asyncio.timeout(8):
            assert await broker.statuses.get() == "offline"
            assert broker.published == [("circadia/status", "offline")]
            broker.reject_room_states = False
            assert await broker.statuses.get() == "online"
        assert [topic for topic, _ in broker.published[1:]] == [
            *(f"circadia/rooms/{room}/state" for room in CONFIG.rooms),
            *(f"circadia/v1/rooms/{room}/capabilities" for room in CONFIG.home.rooms),
            "circadia/v1/home/state",
            "circadia/status",
        ]


async def test_missing_broker_echo_keeps_the_service_offline(
    broker: Broker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mqtt, "_SYNC_TIMEOUT_SECONDS", 0.1)
    broker.echo = False
    gateway, engine, inbox = service()
    async with running(gateway.run(engine, inbox, SETTINGS)):
        assert await asyncio.wait_for(broker.statuses.get(), timeout=3) == "offline"
        assert broker.published == [("circadia/status", "offline")]


async def test_sensor_changes_during_startup_are_in_the_first_room_snapshot(
    broker: Broker, monkeypatch: pytest.MonkeyPatch
) -> None:
    gateway, engine, inbox = service()
    original = broker.publish

    async def publish(topic: str, payload: str, *, qos: int, retain: bool) -> None:
        if topic == "circadia/rooms/hallway/state":
            await engine.handle("study", ZigbeeBridgeAvailabilityEvent(online=True))
        await original(topic, payload, qos=qos, retain=retain)

    monkeypatch.setattr(broker, "publish", publish)
    async with running(gateway.run(engine, inbox, SETTINGS)):
        assert await asyncio.wait_for(broker.statuses.get(), timeout=5) == "online"
        snapshots = [
            json.loads(data)["bridge"]
            for topic, data in broker.published
            if topic == "circadia/rooms/study/state"
        ]
        assert snapshots == [True]


async def test_shutdown_completes_when_the_offline_status_cannot_be_sent(
    broker: Broker,
) -> None:
    gateway, engine, inbox = service()
    broker.reject_offline = True
    async with running(gateway.run(engine, inbox, SETTINGS)) as [task]:
        async with asyncio.timeout(3):
            assert await broker.statuses.get() == "online"
        task.cancel()
        await asyncio.wait({task}, timeout=0.5)
        cancelled_in_time = task.cancelled()
        broker.reject_offline = False
        assert cancelled_in_time


async def test_failed_publish_reconnects_and_republishes_without_stopping_the_room(
    broker: Broker,
) -> None:
    gateway, engine, inbox = service()
    async with running(inbox.run(), gateway.run(engine, inbox, SETTINGS)) as [
        room_worker,
        _,
    ]:
        async with asyncio.timeout(8):
            assert await broker.statuses.get() == "online"
            broker.reject_room_states = True
            inbox.put("hallway", ZigbeeBridgeAvailabilityEvent(online=True))
            await broker.rejected.wait()
            broker.reject_room_states = False
            broker.published.clear()
            assert await broker.statuses.get() == "offline"
            assert await broker.statuses.get() == "online"
        assert broker.sessions == 2
        sensors_still_trusted = engine.states["hallway"].zigbee_bridge_online
        assert sensors_still_trusted
        assert {topic for topic, _ in broker.published} >= {
            f"circadia/rooms/{room}/state" for room in CONFIG.rooms
        }
        assert not room_worker.done()
    assert broker.published[-1] == ("circadia/status", "offline")


async def test_a_new_configuration_publishes_new_rooms_and_clears_removed_ones(
    broker: Broker,
) -> None:
    gateway, engine, inbox = service()
    candidate = example(
        "circadia",
        {
            "rooms/bath": {
                "lamps": {"mirror": {"hue": "Bath mirror"}},
                "sensors": {"door": {"zigbee": "bath door", "detects": "motion"}},
            },
            "rooms/study": None,
            "ids/hue_lamps/Bath mirror": "00000000-0000-4000-8000-000000000009",
            "ids/zigbee/bath door": "0x0000000000000009",
        },
    )
    async with running(gateway.run(engine, inbox, SETTINGS)):
        async with asyncio.timeout(3):
            assert await broker.statuses.get() == "online"
            broker.published.clear()
            engine.update_policies(candidate.policies(), changed_scenes={})
            await gateway.rebind(candidate)
        [(added, state), removed] = [
            item for item in broker.published if item[0].startswith("circadia/rooms/")
        ]
        assert added == "circadia/rooms/bath/state"
        assert json.loads(state)["occupied"] is None
        assert removed == ("circadia/rooms/study/state", "")
        assert broker.sessions == 1
