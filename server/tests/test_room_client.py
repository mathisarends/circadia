import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Self
from zoneinfo import ZoneInfo

import aiomqtt
import pytest
from fastapi_canon.integrations.websockets.testing import RpcTestClient
from pydantic import SecretStr
from screens import watch

from circadia.adapters.encoding import encode
from circadia.adapters.offline import VirtualClock
from circadia.adapters.room_api import RequestDecoder, state_payload
from circadia.config import MqttSettings, load
from circadia.domain import (
    ModeEvent,
    OffRequestedEvent,
    RoomRequest,
    SceneRequestedEvent,
    State,
)
from server.app import SESSION_PATH, create_app
from server.application.home_control import RequestNotDelivered
from server.application.home_view import HomeView, LampChanged, RoomChanged, RoomInfo, SensorInfo
from server.domain.floorplan import Floorplan
from server.domain.status import LampStatus
from server.infrastructure.di import ApiOptions
from server.infrastructure.room_client import RoomClient

CONFIG = load(Path("config/circadia.yaml"))
ROOMS = (
    RoomInfo("hallway", "Hallway", lamps=("ceiling",), sensors=(SensorInfo("door", "motion"),)),
    RoomInfo(
        "study",
        "Study",
        lamps=("desk",),
        sensors=(SensorInfo("chair", "presence"), SensorInfo("door", "motion")),
    ),
)
SETTINGS = MqttSettings(username="test", password=SecretStr("test"))
CHAIR = "0x0000000000000002"  # The presence sensor in the study.
DESK = "00000000-0000-4000-8000-000000000002"  # The Hue lamp on the study's desk.


class Broker:
    """Stand in for `aiomqtt.Client`. A delivered None ends the session."""

    def __init__(self) -> None:
        self.identifiers: list[object] = []
        self.sessions: asyncio.Queue[str] = asyncio.Queue()
        self.published: list[tuple[str, bytes]] = []
        self.refuse_publish = False
        self._incoming: asyncio.Queue[aiomqtt.Message | None] = asyncio.Queue()

    def __call__(self, *_args: object, identifier: object = None, **_options: object) -> Self:
        self.identifiers.append(identifier)
        return self

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def subscribe(self, topic: str, *, qos: int) -> None:
        assert qos == 1
        self.sessions.put_nowait(topic)

    async def publish(self, topic: str, payload: bytes, *, qos: int) -> None:
        assert qos == 1
        if self.refuse_publish:
            raise aiomqtt.MqttError("no acknowledgement")
        self.published.append((topic, payload))

    @property
    def messages(self) -> Self:
        return self

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> aiomqtt.Message:
        message = await self._incoming.get()
        if message is None:
            raise aiomqtt.MqttError("connection lost")
        return message

    def deliver(self, topic: str, payload: bytes) -> None:
        self._incoming.put_nowait(aiomqtt.Message(topic, payload, 1, True, 1, None))

    def drop(self) -> None:
        self._incoming.put_nowait(None)

    async def connected(self) -> str:
        async with asyncio.timeout(5):
            return await self.sessions.get()


class Notes:
    def __init__(self) -> None:
        self.records: list[tuple[str, str]] = []

    def record(self, kind: str, room: str, **_fields: object) -> None:
        self.records.append((kind, room))


@pytest.fixture
def broker(monkeypatch: pytest.MonkeyPatch) -> Broker:
    broker = Broker()
    monkeypatch.setattr("circadia.adapters.mqtt.aiomqtt.Client", broker)
    return broker


def clock() -> VirtualClock:
    return VirtualClock(datetime(2026, 3, 1, 17, tzinfo=UTC), ZoneInfo(CONFIG.timezone))


@asynccontextmanager
async def following(broker: Broker) -> AsyncGenerator[tuple[RoomClient, HomeView, Notes]]:
    time = clock()
    view = HomeView(ROOMS, Floorplan(), time)
    notes = Notes()
    client = RoomClient(CONFIG, view, time, notes)
    task = asyncio.create_task(client.run(SETTINGS))
    try:
        assert await broker.connected() == "circadia/rooms/+/state"
        yield client, view, notes
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def state(room: str, current: State) -> bytes:
    policy = CONFIG.rooms[room].policy
    payload = state_payload(
        current, policy=policy, zigbee_is_ready=True, observed=clock().local(), elapsed=0
    )
    return encode(payload).encode()


async def test_room_states_reach_the_view_with_the_names_of_the_configuration(
    broker: Broker,
) -> None:
    occupied = State(
        occupied=True, light_on=True, applied_scene="bright", readings={CHAIR: True}
    ).with_context(unreachable_lights=frozenset({DESK}))

    async with following(broker) as (_client, view, _notes):
        screen = await watch(view)
        broker.deliver("circadia/rooms/study/state", state("study", occupied))
        room, lamp = await screen.take(2)
        await screen.close()

    assert isinstance(room, RoomChanged) and room.room == "study"
    status = room.status
    assert (status.occupied, status.light_on, status.scene) == (True, True, "bright")
    assert status.active_sensors == ("chair",)
    assert status.unreachable_lamps == frozenset({"desk"})
    assert status.observed_at == clock().local()
    assert status.next_change == CONFIG.rooms["study"].policy.next_change(clock().local())
    assert lamp == LampChanged(2, "study", "desk", LampStatus(reachable=False))


async def test_cleared_unknown_and_broken_states_are_skipped(broker: Broker) -> None:
    async with following(broker) as (_client, view, notes):
        screen = await watch(view)
        broker.deliver("circadia/rooms/cellar/state", state("study", State()))
        broker.deliver("circadia/rooms/study/state", b"")
        broker.deliver("circadia/rooms/study/state", b'{"reason": "vacant"}')
        broker.deliver("circadia/rooms/hallway/state", state("hallway", State()))
        [change] = await screen.take(1)
        await screen.close()

    assert isinstance(change, RoomChanged) and change.room == "hallway"
    assert view.snapshot().rooms[1].status is None
    assert notes.records == [("invalid_room_state", "study")]


@pytest.mark.parametrize(
    ("room", "request_"),
    [
        ("study", SceneRequestedEvent("bright")),
        ("hallway", OffRequestedEvent()),
        ("kitchen", ModeEvent(None)),
    ],
)
async def test_requests_reach_the_engine_on_the_intent_topic_of_the_room(
    broker: Broker, room: str, request_: RoomRequest
) -> None:
    async with following(broker) as (client, _view, _notes):
        await client.send(room, request_)

    [(topic, payload)] = broker.published
    assert topic == f"circadia/rooms/{room}/intent"
    assert RequestDecoder(CONFIG).decode(topic, payload) == [(room, request_)]


async def test_screen_correlation_reaches_mqtt_only_for_its_request(broker: Broker) -> None:
    app = create_app(ApiOptions(offline=True))
    async with app.router.lifespan_context(app), RpcTestClient(app, SESSION_PATH) as rpc:
        client = await app.state.dishka_container.get(RoomClient)
        task = asyncio.create_task(client.run(SETTINGS))
        try:
            await broker.connected()
            await rpc.request("rooms.turn_off", {"room": "hallway", "correlation_id": "screen-42"})
            await rpc.request("rooms.resume", {"room": "hallway"})
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert [json.loads(data) for _, data in broker.published] == [
        {"action": "off", "correlation_id": "screen-42"},
        {"action": "clear_override"},
    ]


async def test_requests_fail_at_once_without_the_broker(broker: Broker) -> None:
    client = RoomClient(CONFIG, HomeView((), Floorplan(), clock()), clock(), Notes())

    with pytest.raises(RequestNotDelivered, match="not connected"):
        await client.send("study", OffRequestedEvent())

    async with following(broker) as (client, _view, _notes):
        broker.refuse_publish = True
        with pytest.raises(RequestNotDelivered, match="no acknowledgement"):
            await client.send("study", OffRequestedEvent())
    assert broker.published == []


async def test_the_client_reconnects_after_losing_the_broker(
    broker: Broker, monkeypatch: pytest.MonkeyPatch
) -> None:
    delays: list[float] = []
    pause = asyncio.sleep

    async def sleep(seconds: float) -> None:
        if seconds:
            delays.append(seconds)
        await pause(0)

    monkeypatch.setattr("server.infrastructure.room_client.asyncio.sleep", sleep)
    async with following(broker) as (client, _view, notes):
        broker.drop()
        assert await broker.connected() == "circadia/rooms/+/state"
        await client.send("hallway", OffRequestedEvent())

    assert delays == [1]
    assert notes.records == [("room_client_disconnected", "")]
    assert broker.identifiers == ["circadia-api-rooms", "circadia-api-rooms"]
    assert [topic for topic, _ in broker.published] == ["circadia/rooms/hallway/intent"]
