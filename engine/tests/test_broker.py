"""End-to-end with a disposable loopback broker and the hardware-free service."""

import asyncio
import json
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import AsyncGenerator, Callable, Iterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import aiomqtt
import httpx2
import pytest
from homes import example
from hue_bridge import FakeBridge, until
from z2mify.testing import binary, numeric

from circadia import runtime
from circadia.adapters import fritz
from circadia.adapters.diagnostics import send_intent
from circadia.adapters.hue import HueLights
from circadia.adapters.timeline import (
    Audience,
    EventFilter,
    Kind,
    Light,
    Origin,
    Timeline,
)
from circadia.application import Clock
from circadia.calibration import calibrate
from circadia.config import Config, HueScene, MqttSettings, load
from circadia.onboarding import draft
from circadia.runtime import Explanation, discover, explain, serve


@pytest.fixture
def broker(tmp_path: Path) -> Iterator[int]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    if exe := shutil.which("mosquitto"):
        command = [exe, "-p", str(port)]
    elif exe := shutil.which("amqtt"):
        conf = tmp_path / "broker.conf"
        conf.write_text(
            f"listeners:\n  default:\n    type: tcp\n    bind: 127.0.0.1:{port}\n"
            "plugins:\n  amqtt.plugins.authentication.AnonymousAuthPlugin:\n"
            "    allow_anonymous: true\n"
        )
        command = [exe, "-c", str(conf)]
    else:
        raise RuntimeError("Install the dev dependencies for the MQTT broker test")
    with (
        (tmp_path / "broker.log").open("w+") as output,
        subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT) as process,
    ):
        try:
            deadline = time.monotonic() + 20
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                output.seek(0)
                raise RuntimeError(f"Broker failed to start: {output.read()}")
            yield port
        finally:
            if sys.platform == "win32" and process.poll() is None:
                subprocess.run(
                    ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    check=False,
                )
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()


MOTION = {**binary("occupancy", value_on="ON", value_off="OFF"), "property": "moving"}
PIR_DEFINITION = {"definition": {"exposes": [MOTION, numeric("illuminance")]}}


HALLWAY_STATE = "circadia/rooms/hallway/state"


async def hallway_state(
    device: aiomqtt.Client, reached: Callable[[dict[str, Any]], object]
) -> None:
    async for message in device.messages:
        if str(message.topic) == HALLWAY_STATE:
            state = json.loads(bytes(message.payload))
            if reached(state):
                return


async def exercise(
    config: Config, port: int
) -> tuple[list[bool | None], aiomqtt.Message]:
    address = next(iter(config.sensors_for("hallway")))
    async with aiomqtt.Client("127.0.0.1", port) as device:
        await device.subscribe("circadia/#", qos=1)
        for suffix, payload in [
            ("hall/availability", {"state": "online"}),
            (
                "bridge/devices",
                [{"friendly_name": "hall", "ieee_address": address, **PIR_DEFINITION}],
            ),
            ("bridge/state", {"state": "online"}),
            ("hall", {"moving": "ON"}),
        ]:
            await device.publish(
                f"zigbee2mqtt/{suffix}", json.dumps(payload), qos=1, retain=True
            )
        service = asyncio.create_task(serve(config, simulate_lights=True))
        try:
            async with asyncio.timeout(15):
                async for message in device.messages:
                    if str(message.topic) == HALLWAY_STATE:
                        state = json.loads(bytes(message.payload))
                        assert state["light_on"] is None
                        assert state["zigbee_ready"] == state["ready"]
                        if state["zigbee_ready"]:
                            assert state["bridge"] and state["online"] == [address]
                            break
                await device.publish("zigbee2mqtt/hall", b"broken", qos=1)
                await device.publish(
                    "zigbee2mqtt/hall", b'{"moving":"ON","illuminance":2}', qos=1
                )
                observed: list[bool | None] = []
                async for message in device.messages:
                    if str(message.topic) == HALLWAY_STATE:
                        state = json.loads(bytes(message.payload))
                        observed.append(state["light_on"])
                        assert state["turn_off_retry_at"] is None
                        assert state["off_at"] == state["vacancy_deadline"]
                        if observed[-1] is True:
                            assert state["vacancy_deadline"] is not None
                        if observed[-1] is False:
                            break
                intent_topic = "circadia/rooms/hallway/intent"
                await device.publish(intent_topic, b"broken", qos=1)
                await device.publish(intent_topic, b'{"action":"set_override"}', qos=1)
                await hallway_state(
                    device,
                    lambda state: state["automatic_scenes_paused_until"] is not None,
                )
                async with aiomqtt.Client("127.0.0.1", port) as observer:
                    await observer.subscribe(HALLWAY_STATE)
                    retained = await anext(observer.messages)
                    return observed, retained
        finally:
            service.cancel()
            with suppress(asyncio.CancelledError):
                await service


@pytest.mark.broker
def test_broker_roundtrip(broker: int, monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {
        "HOST": "127.0.0.1",
        "PORT": str(broker),
        "USERNAME": "test",
        "PASSWORD": "test",
    }.items():
        monkeypatch.setenv("MQTT_" + key, value)
    config = example("circadia", {"rooms/hallway/turn_off_after": "600ms"})
    with _runner_with_socket_callbacks() as runner:
        observed, retained = runner.run(exercise(config, broker))
    assert observed == [True, False]
    assert retained.retain
    state = json.loads(bytes(retained.payload))
    assert state["occupied"] is False
    assert state["vacancy_deadline"] is None
    assert state["override_until"] == state["automatic_scenes_paused_until"] is not None


@pytest.mark.broker
def test_live_service_tells_the_echo_of_a_request_from_a_manual_change(
    broker: int,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    database = tmp_path / "home.db"
    monkeypatch.setenv("CIRCADIA_TIMELINE", str(database))
    monkeypatch.setenv("CIRCADIA_PUBLISH_EVENTS", "true")
    for key, value in {
        "HOST": "127.0.0.1",
        "PORT": str(broker),
        "USERNAME": "test",
        "PASSWORD": "test",
    }.items():
        monkeypatch.setenv("MQTT_" + key, value)
    home = load(Path("config/circadia.yml"))
    bridge = FakeBridge()
    lamp = str(home.lights_for("hallway")[0])

    @asynccontextmanager
    async def connect(config: Config, clock: Clock) -> AsyncGenerator[HueLights]:
        async with bridge.hue:
            yield HueLights(bridge.hue, config, clock)

    monkeypatch.setattr(runtime, "connect_hue", connect)

    async def probe() -> None:
        async with (
            aiomqtt.Client("127.0.0.1", broker) as device,
            aiomqtt.Client("127.0.0.1", broker) as observer,
        ):
            await device.subscribe(HALLWAY_STATE)
            await observer.subscribe("circadia/events", qos=1)
            for line in (
                await asyncio.to_thread(Path("examples/hallway.jsonl").read_text)
            ).splitlines()[:3]:
                frame = json.loads(line)
                await device.publish(
                    frame["topic"], json.dumps(frame["payload"]), qos=1, retain=True
                )
            await device.publish(
                "zigbee2mqtt/hall_pir", '{"occupancy":true}', qos=1, retain=True
            )
            service = asyncio.create_task(serve(home))
            try:
                await hallway_state(device, lambda state: state["ready"])
                await bridge.settle()
                for _ in range(2):
                    await device.publish(
                        "zigbee2mqtt/hall_pir", '{"occupancy":true}', qos=1
                    )
                await until(lambda: len(bridge.writes) == 1)
                await send_intent(
                    home,
                    "hallway",
                    b'{"action":"off","correlation_id":"screen-42"}',
                    settings=MqttSettings(),
                )
                await hallway_state(
                    device, lambda state: state["reason"] == "manual_off"
                )
                bridge.report("light", lamp, on={"on": False})
                bridge.report("light", lamp, on={"on": True})
                await bridge.settle()
                await hallway_state(device, lambda state: state["reason"] == "manual")
                await _observed_request(observer, database)
            finally:
                service.cancel()
                with suppress(asyncio.CancelledError):
                    await service

    with _runner_with_socket_callbacks() as runner:
        runner.run(asyncio.wait_for(probe(), 15))
    log = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    states = [record for record in log if record["kind"] == "state"]
    manual = [
        state for state in states if state["event_type"] == "ManualLightChangeEvent"
    ]
    assert [state["event"]["light"] for state in manual] == [lamp]
    commands = [record["reason"] for record in log if record["kind"] == "command"]
    assert commands[-1] == "manual_off"
    _check_light_history(database)


def _check_light_history(database: Path) -> None:
    timeline = Timeline(database)
    lights = timeline.events(EventFilter(kind=Kind.LIGHT, room="hallway"))
    updates = [item.event.payload for item in lights.events]
    changes = [
        (item.origin, item.on)
        for item in updates
        if isinstance(item, Light) and not item.snapshot
    ]
    assert changes == [
        (Origin.AUTOMATIC, True),
        (Origin.REQUESTED, False),
        (Origin.MANUAL, True),
    ]
    activity = timeline.events(EventFilter(kind=Kind.ACTIVITY))
    assert len(activity.events) == 2
    assert [
        row.event.correlation_id for row in lights.events if row.event.correlation_id
    ] == ["screen-42"]


@pytest.mark.broker
def test_context_source_and_expiry_reach_explain(
    broker: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MQTT_HOST", "127.0.0.1")
    monkeypatch.setenv("MQTT_PORT", str(broker))
    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    config = load(Path("config/adaptive.yml"))

    async def probe() -> Explanation:
        async with aiomqtt.Client("127.0.0.1", broker) as device:
            await device.subscribe("circadia/status")
            service = asyncio.create_task(serve(config, simulate_lights=True))
            try:
                async for message in device.messages:
                    if message.payload == b"online":
                        break
                await device.subscribe("circadia/rooms/studio/state")
                await device.publish(
                    "circadia/rooms/studio/intent",
                    b'{"action":"context","source":"computer","state":"active"}',
                    qos=1,
                )
                async for message in device.messages:
                    if (
                        str(message.topic).endswith("/state")
                        and json.loads(bytes(message.payload))["mode"]
                    ):
                        break
                return await explain(config, "studio")
            finally:
                service.cancel()
                with suppress(asyncio.CancelledError):
                    await service

    with _runner_with_socket_callbacks() as runner:
        report = runner.run(asyncio.wait_for(probe(), 15))
    assert report["mode"] == "work" and report["mode_source"] == "computer"
    assert report["mode_expires_at"] and report["light_on"] is None


@pytest.mark.broker
def test_diagnostics_read_the_broker_without_light_writes(
    broker: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key, value in {
        "HOST": "127.0.0.1",
        "PORT": str(broker),
        "USERNAME": "test",
        "PASSWORD": "test",
    }.items():
        monkeypatch.setenv("MQTT_" + key, value)
    config = load(Path("config/ambient.yml"))
    address = config.rooms["wohnzimmer"].settings.sensors["eingang"].zigbee

    async def probe() -> Explanation:
        async with aiomqtt.Client("127.0.0.1", broker) as device:
            data = [
                {"friendly_name": "door", "ieee_address": address, **PIR_DEFINITION}
            ]
            await device.publish(
                "zigbee2mqtt/bridge/devices", json.dumps(data), qos=1, retain=True
            )
            await device.publish("zigbee2mqtt/bridge/groups", "[]", qos=1, retain=True)
            result = await discover(include_hue=False)
            assert result["devices"] == [
                {
                    "name": "door",
                    "ieee": address,
                    "available": None,
                    "capabilities": ["occupancy", "illuminance"],
                }
            ]
            topic = "circadia/rooms/wohnzimmer/state"
            state = {"active_sensors": [address], "reason": "occupied", "scene": "hell"}
            await device.publish(topic, json.dumps(state), qos=1, retain=True)
            await device.publish("circadia/status", "online", qos=1, retain=True)
            report = await explain(config, "wohnzimmer")
            await device.publish("circadia/status", "offline", qos=1, retain=True)
            with pytest.raises(ValueError, match="offline"):
                await explain(config, "wohnzimmer")
            return report

    with _runner_with_socket_callbacks() as runner:
        observed = runner.run(asyncio.wait_for(probe(), 15))
    assert observed["active"] == ["eingang"] and observed["scene"] == "hell"


@pytest.mark.broker
def test_hue_inventory_to_plan_and_live_calibration(
    broker: int, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for key, value in {
        "MQTT_HOST": "127.0.0.1",
        "MQTT_PORT": str(broker),
        "MQTT_USERNAME": "test",
        "MQTT_PASSWORD": "test",
        "HUE_BRIDGE_IP": "127.0.0.1",
        "HUE_APP_KEY": "test-application-key-for-fixture",
    }.items():
        monkeypatch.setenv(key, value)
    address = "0x0000000000000001"
    room = "00000000-0000-4000-8000-000000000010"
    light = "00000000-0000-4000-8000-000000000011"
    owner = {"rtype": "device", "rid": "00000000-0000-4000-8000-000000000012"}
    scene = "00000000-0000-4000-8000-000000000013"
    resources = {
        "room": {
            "id": room,
            "metadata": {"name": "Flur", "archetype": "hallway"},
            "children": [owner],
        },
        "zigbee_connectivity": {
            "id": "00000000-0000-4000-8000-000000000014",
            "owner": owner,
            "status": "connected",
        },
        "light": {
            "id": light,
            "owner": owner,
            "metadata": {"name": "Decke"},
            "on": {"on": False},
            "dimming": {"brightness": 50},
        },
        "scene": {
            "id": scene,
            "metadata": {"name": "Warm"},
            "group": {"rtype": "room", "rid": room},
            "actions": [
                {
                    "target": {"rtype": "light", "rid": light},
                    "action": {"on": {"on": True}},
                }
            ],
        },
    }

    async def send(
        _client: httpx2.AsyncClient, request: httpx2.Request, **_options: object
    ) -> httpx2.Response:
        assert request.method == "GET"
        resource = resources[request.url.path.split("/")[-1]]
        return httpx2.Response(
            200, json={"data": [resource], "errors": []}, request=request
        )

    monkeypatch.setattr(httpx2.AsyncClient, "send", send)

    path = tmp_path / "circadia.yml"

    async def exercise_setup() -> None:
        async with aiomqtt.Client("127.0.0.1", broker) as device:
            data = [
                {"friendly_name": "Flur/PIR", "ieee_address": address, **PIR_DEFINITION}
            ]
            await device.publish(
                "zigbee2mqtt/bridge/devices", json.dumps(data), qos=1, retain=True
            )
            await device.publish("zigbee2mqtt/bridge/groups", "[]", qos=1, retain=True)
            observed = await discover(include_hue=True)
            assert observed["lights"] == [
                {
                    "id": light,
                    "name": "Decke",
                    "available": True,
                    "dimmable": True,
                    "temperature": False,
                }
            ]
            drafted = draft(observed, "UTC", [], compact=True)
            await asyncio.to_thread(path.write_text, drafted.text, encoding="utf-8")
            config = load(path)
            assert tuple(map(str, config.lights_for("flur"))) == (light,)
            assert config.rooms["flur"].scenes["warm"] == HueScene(UUID(scene))
            # smelt: ignore[tests/nondeterministic-data] -- Calibration accepts only readings that are fresh by the wall clock.
            state = {
                "light_on": False,
                "ambient_sensor": address,
                "online": [address],
                "ambient_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
                "ambient_lux": 34,
                "bridge": True,
            }
            await device.publish(
                "circadia/rooms/flur/state", json.dumps(state), qos=1, retain=True
            )
            await device.publish("circadia/status", "online", qos=1, retain=True)
            result = await calibrate(
                path, "flur", readings=None, samples=1, timeout_seconds=5, apply=True
            )
            assert result["applied"]

    with _runner_with_socket_callbacks() as runner:
        runner.run(asyncio.wait_for(exercise_setup(), 15))
    assert load(path).policies()["flur"].daylight == 35


@pytest.mark.broker
def test_speaker_reports_reach_the_private_history_only(
    broker: int,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db = tmp_path / "home.db"
    monkeypatch.setenv("CIRCADIA_TIMELINE", str(db))
    monkeypatch.setenv("CIRCADIA_PUBLISH_EVENTS", "true")
    monkeypatch.setenv("MQTT_HOST", "127.0.0.1")
    monkeypatch.setenv("MQTT_PORT", str(broker))
    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    config = example(
        "circadia", {"presence": {"people": {"alex": {}}, "accept_speakers": True}}
    )
    with _runner_with_socket_callbacks() as runner:
        runner.run(asyncio.wait_for(_exercise_recognition(config, broker), 15))
    timeline = Timeline(db)
    (report,) = timeline.events(EventFilter(audience=Audience.PEOPLE)).events
    assert report.event.correlation_id == str(UUID(int=2))
    assert report.event.room == "hallway"
    assert all(r.event.payload.kind != Kind.SPEAKER for r in timeline.events().events)
    assert "private-name" not in capsys.readouterr().out


async def _exercise_recognition(config: Config, port: int) -> None:
    topic = "circadia/observations/speaker"
    # smelt: ignore[tests/nondeterministic-data] -- The service accepts only speaker reports that are fresh by the wall clock.
    report = {
        "id": str(UUID(int=1)),
        "occurred_at": datetime.now(UTC).isoformat(),
        "room": "hallway",
        "person": "alex",
        "confidence": 0.95,
    }
    async with aiomqtt.Client("127.0.0.1", port) as observer:
        await observer.subscribe("circadia/status")
        await observer.subscribe("circadia/events", qos=1)
        await observer.publish(topic, json.dumps(report), qos=1, retain=True)
        await observer.publish("zigbee2mqtt/bridge/devices", "[]", qos=1, retain=True)
        await observer.publish(
            "zigbee2mqtt/bridge/state", '{"state":"online"}', qos=1, retain=True
        )
        service = asyncio.create_task(serve(config, simulate_lights=True))
        try:
            async for message in observer.messages:
                if (
                    str(message.topic) == "circadia/status"
                    and message.payload == b"online"
                ):
                    break
            await observer.subscribe(HALLWAY_STATE)
            await hallway_state(observer, lambda state: state["bridge"])
            invalid = json.dumps({**report, "person": "private-name"})
            await observer.publish(topic, invalid, qos=1)
            payload = json.dumps({**report, "id": str(UUID(int=2))})
            await observer.publish(topic, payload, qos=1)
            await observer.publish(topic, payload, qos=1)
            await observer.publish(
                "circadia/rooms/hallway/intent", '{"action":"off"}', qos=1
            )
            async for message in observer.messages:
                if str(message.topic) != "circadia/events":
                    continue
                event = json.loads(bytes(message.payload))["event"]
                assert "alex" not in str(event)
                if event["payload"]["kind"] == "intent.received":
                    return
            raise AssertionError("Closed event stream")
        finally:
            service.cancel()
            with suppress(asyncio.CancelledError):
                await service


async def _observed_request(observer: aiomqtt.Client, database: Path) -> None:
    async for message in observer.messages:
        assert isinstance(message.payload, bytes | bytearray)
        record = json.loads(message.payload)
        event = record["event"]
        if event["payload"]["kind"] != "light.changed" or not event["correlation_id"]:
            continue
        assert not message.retain
        timeline = Timeline(database)
        page = await asyncio.to_thread(timeline.events, after=record["sequence"] - 1)
        assert page.events[0].event.model_dump(mode="json") == event
        return
    raise AssertionError("Closed event stream")


class _TwoPhoneRouter:
    def __init__(self, **_options: object) -> None:
        pass

    def get_hosts_info(self) -> list[dict[str, object]]:
        return [
            {"name": "Phone A", "mac": "first", "status": True},
            {"name": "Phone B", "mac": "second", "status": False},
        ]


@pytest.mark.broker
def test_home_context_and_heating_over_mqtt(
    broker: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fritz, "FritzHosts", _TwoPhoneRouter)
    monkeypatch.setenv("FRITZ_USERNAME", "fake")
    monkeypatch.setenv("FRITZ_PASSWORD", "fake")
    monkeypatch.setenv("MQTT_HOST", "127.0.0.1")
    monkeypatch.setenv("MQTT_PORT", str(broker))
    monkeypatch.setenv("MQTT_USERNAME", "test")
    monkeypatch.setenv("MQTT_PASSWORD", "test")
    config = example(
        "circadia",
        {
            "presence": {
                "publish_people": True,
                "devices": ["Phone A", "Phone B"],
                "people": {
                    "p1": {"devices": ["phone a", "missing"]},
                    "p2": {"devices": ["Phone B"]},
                },
            },
            "rooms/bath": {
                "heating": {"schedule": {"00:00": 20}},
                "thermostats": {"valve": {"zigbee": "Radiator"}},
            },
            "ids/zigbee/Radiator": "0x0000000000000009",
        },
    )
    with _runner_with_socket_callbacks() as runner:
        person = runner.run(asyncio.wait_for(_home_context(config, broker), timeout=20))
    assert person["source"] == "wifi"
    observed = datetime.fromisoformat(person["observed_at"])
    assert datetime.fromisoformat(person["valid_until"]) - observed == timedelta(
        seconds=90
    )


async def _home_context(config: Config, port: int) -> dict[str, str]:
    async with aiomqtt.Client("127.0.0.1", port) as device:
        await device.subscribe("circadia/status")
        removed = "circadia/v1/people/previous/home"
        await device.publish(removed, '{"state":"home"}', qos=1, retain=True)
        await device.subscribe(removed, qos=1)
        await device.publish(
            "circadia/v1/rooms/bath/heating/intent",
            '{"action":"set_temperature","temperature":26,"duration":"45m"}',
            qos=1,
            retain=True,
        )
        radar = {"definition": {"exposes": [binary("presence")]}}
        climate = {
            "type": "climate",
            "features": [
                numeric("occupied_heating_setpoint", access=7),
                numeric("local_temperature"),
            ],
        }
        devices = [
            {"friendly_name": "chair", "ieee_address": "0x0000000000000002", **radar},
            {
                "friendly_name": "valve",
                "ieee_address": "0x0000000000000009",
                "definition": {"exposes": [climate]},
            },
        ]
        await device.publish(
            "zigbee2mqtt/bridge/devices", json.dumps(devices), qos=1, retain=True
        )
        await device.publish(
            "zigbee2mqtt/bridge/state", '{"state":"online"}', qos=1, retain=True
        )
        await device.publish(
            "zigbee2mqtt/chair/availability", '{"state":"online"}', qos=1, retain=True
        )
        service = asyncio.create_task(serve(config, simulate_lights=True))
        try:
            cleared = False
            async for message in device.messages:
                if str(message.topic) == removed and not message.payload:
                    cleared = True
                if message.payload == b"online":
                    break
            assert cleared, "The old person snapshot was still available at startup"
            await device.unsubscribe(removed)
            await device.subscribe("circadia/v1/#", qos=1)
            await device.subscribe("circadia/rooms/study/state", qos=1)
            snapshots = {}
            async for message in device.messages:
                topic = str(message.topic)
                if topic == removed:
                    assert not message.payload
                    continue
                assert b"Phone" not in bytes(message.payload)
                snapshots[topic] = json.loads(bytes(message.payload))
                if (
                    snapshots.get("circadia/v1/people/p1/home", {}).get("state")
                    == "home"
                    and snapshots.get("circadia/v1/people/p2/home", {}).get("state")
                    == "away"
                    and snapshots.get("circadia/v1/home/state", {}).get("state")
                    == "home"
                    and "circadia/v1/rooms/bath/capabilities" in snapshots
                    and "circadia/v1/rooms/bath/heating/state" in snapshots
                    and "circadia/v1/rooms/study/capabilities" in snapshots
                    and "0x0000000000000002"
                    in snapshots.get("circadia/rooms/study/state", {}).get("online", [])
                ):
                    break
            bath = snapshots["circadia/v1/rooms/bath/capabilities"]
            assert bath["heating"] and not bath["lighting"]
            assert (
                snapshots["circadia/v1/rooms/bath/heating/state"]["mode"] == "schedule"
            )
            study = snapshots["circadia/v1/rooms/study/capabilities"]
            assert (
                "warm" in study["scenes"]
                and study["sensors"]["chair"]["type"] == "presence"
            )
            await _observe_activity(device)
            await _request_heat(device)
            return snapshots["circadia/v1/people/p1/home"]
        finally:
            service.cancel()
            with suppress(asyncio.CancelledError):
                await service


async def _observe_activity(device: aiomqtt.Client) -> None:
    for active in (True, True, False):
        await device.publish(
            "zigbee2mqtt/chair", json.dumps({"presence": active}), qos=1
        )
    await device.publish("zigbee2mqtt/chair/availability", '{"state":"offline"}', qos=1)
    readings = []
    async for message in device.messages:
        if str(message.topic) == "circadia/v1/rooms/study/activity":
            assert not message.retain
            readings.append(json.loads(bytes(message.payload)))
            if len(readings) == 3:
                break
    assert [item["active"] for item in readings] == [True, False, None]
    assert len({item["event_id"] for item in readings}) == 3
    assert {item["sensor"] for item in readings} == {"chair"}


async def _request_heat(device: aiomqtt.Client) -> None:
    prefix = "circadia/v1/rooms/bath/heating/"
    await device.publish(
        "zigbee2mqtt/valve",
        '{"local_temperature":18.5,"occupied_heating_setpoint":20}',
        qos=1,
    )
    await device.publish(
        prefix + "intent",
        '{"action":"set_temperature","temperature":22,"duration":"45m"}',
        qos=1,
    )
    async for message in device.messages:
        if str(message.topic) == prefix + "state":
            report = json.loads(bytes(message.payload))
            if (
                report["mode"] == "override"
                and report["thermostats"]["valve"]["temperature"] is not None
            ):
                assert report["target_temperature"] == 22 and report["override_until"]
                assert report["thermostats"]["valve"]["temperature"] == 18.5
                measured = datetime.fromisoformat(
                    report["thermostats"]["valve"]["measured_at"]
                )
                assert measured.utcoffset() == timedelta(0)
                assert not report["control"]
                break
    await device.publish(prefix + "intent", '{"action":"clear_override"}', qos=1)
    async for message in device.messages:
        if str(message.topic) == prefix + "state":
            report = json.loads(bytes(message.payload))
            if report["mode"] == "schedule":
                assert report["target_temperature"] == 20
                assert report["override_until"] is None
                break


def _runner_with_socket_callbacks() -> asyncio.Runner:
    return asyncio.Runner(loop_factory=asyncio.SelectorEventLoop)
