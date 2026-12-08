"""End-to-end with a disposable loopback broker and the hardware-free service."""

import asyncio
import json
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

import aiomqtt
import pytest

from circadia.config import Config, load
from circadia.runtime import serve

# z2mify knows a device's values from the exposes in its definition.
OCCUPANCY = {"type": "binary", "name": "occupancy", "property": "occupancy", "access": 1}
ILLUMINANCE = {"type": "numeric", "name": "illuminance", "property": "illuminance", "access": 1}
MOTION = {
    "type": "EndDevice",
    "definition": {"exposes": [OCCUPANCY | {"value_on": True, "value_off": False}, ILLUMINANCE]},
}


@pytest.fixture
def broker(tmp_path: Path) -> Iterator[int]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    conf = tmp_path / "broker.conf"
    if exe := shutil.which("mosquitto"):
        conf.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\n")
    elif exe := shutil.which("amqtt"):
        conf.write_text(
            f"listeners:\n  default:\n    type: tcp\n    bind: 127.0.0.1:{port}\n"
            "plugins:\n  amqtt.plugins.authentication.AnonymousAuthPlugin:\n"
            "    allow_anonymous: true\n"
        )
    else:
        raise RuntimeError("Install the dev dependencies for the MQTT broker test")
    with (
        (tmp_path / "broker.log").open("w+") as output,
        subprocess.Popen(
            [exe, "-c", str(conf)], stdout=output, stderr=subprocess.STDOUT
        ) as process,
    ):
        try:
            deadline = time.monotonic() + 10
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
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()


async def exercise(config: Config, port: int) -> tuple[list[bool | None], aiomqtt.Message]:
    address = next(iter(config.rooms["hallway"].sensors))
    state_topic = "circadia/rooms/hallway/state"
    async with aiomqtt.Client("127.0.0.1", port) as device:
        await device.subscribe("circadia/#", qos=1)
        for suffix, payload in [
            ("hall/availability", {"state": "online"}),
            ("bridge/devices", [{"friendly_name": "hall", "ieee_address": address, **MOTION}]),
            ("bridge/state", {"state": "online"}),
            ("hall", {"occupancy": True}),
        ]:
            await device.publish(f"zigbee2mqtt/{suffix}", json.dumps(payload), qos=1, retain=True)
        service = asyncio.create_task(serve(config, simulate_lights=True))
        try:
            async with asyncio.timeout(15):
                async for message in device.messages:
                    if str(message.topic) == state_topic:
                        state = json.loads(bytes(message.payload))
                        assert state["light_on"] is None
                        assert state["zigbee_ready"] == state["ready"]
                        if state["zigbee_ready"]:
                            assert state["bridge"] and state["online"] == [address]
                            break
                await device.publish("zigbee2mqtt/hall", b"broken", qos=1)
                await device.publish(
                    "zigbee2mqtt/hall", b'{"occupancy":true,"illuminance":2}', qos=1
                )
                observed: list[bool | None] = []
                async for message in device.messages:
                    if str(message.topic) == state_topic:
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
                async for message in device.messages:
                    if str(message.topic) == state_topic:
                        state = json.loads(bytes(message.payload))
                        if state["automatic_scenes_paused_until"] is not None:
                            break
                async with aiomqtt.Client("127.0.0.1", port) as observer:
                    await observer.subscribe(state_topic)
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
    data = load(Path("config/circadia.yaml")).model_dump()
    data["rooms"]["hallway"]["timeout"] = 0.6
    config = Config.model_validate(data)
    # Paho needs socket callbacks, which the default Windows event loop lacks.
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        observed, retained = runner.run(exercise(config, broker))
    assert observed == [True, False]
    assert retained.retain
    state = json.loads(bytes(retained.payload))
    assert state["occupied"] is False
    assert state["vacancy_deadline"] is None
    assert state["override_until"] == state["automatic_scenes_paused_until"] is not None
