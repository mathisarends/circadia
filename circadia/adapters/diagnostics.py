"""One-shot observations, independent of the two long-lived MQTT sessions."""

import asyncio
import json
from typing import Any

import aiomqtt
import httpx2
from hueify import Hueify
from hueify.errors import HueifyError
from z2mify import Z2M, Z2MError

from circadia.adapters.topics import MqttTopic
from circadia.adapters.zigbee import mqtt_transport
from circadia.config import HueSettings, MqttSettings

_TIMEOUT_SECONDS = 10
_DISCOVERY_ID = "circadia-discover"


async def read_room(room: str, settings: MqttSettings) -> dict[str, Any]:
    topic = f"{MqttTopic.ROOM_PREFIX}{room}{MqttTopic.STATE_SUFFIX}"
    client = aiomqtt.Client(
        settings.host,
        settings.port,
        username=settings.username,
        password=settings.password.get_secret_value(),
    )
    status = None
    state = None
    try:
        async with asyncio.timeout(_TIMEOUT_SECONDS), client:
            await client.subscribe(MqttTopic.STATUS)
            await client.subscribe(topic)
            async for message in client.messages:
                payload = message.payload
                if not isinstance(payload, (str, bytes, bytearray)):
                    continue
                if str(message.topic) == MqttTopic.STATUS:
                    status = payload if isinstance(payload, str) else payload.decode()
                    if status != "online":
                        raise ValueError(
                            "Circadia is offline. The retained room state may be stale."
                        )
                elif str(message.topic) == topic:
                    state = json.loads(payload)
                if status == "online" and isinstance(state, dict):
                    return state
    except (TimeoutError, aiomqtt.MqttError) as exc:
        raise ValueError(f"No live status and state for {room}. Check MQTT access.") from exc
    raise ValueError("Broker disconnected before the room state arrived")


async def inventory(settings: MqttSettings, hue: HueSettings | None) -> dict[str, object]:
    transport = mqtt_transport(settings, client_id=_DISCOVERY_ID)
    try:
        async with Z2M(transport=transport, client_id=_DISCOVERY_ID) as client:
            devices = [
                {
                    "name": device.name,
                    "ieee": device.ieee,
                    "available": device.available,
                    "capabilities": [cap.name for cap in device.capabilities],
                }
                for device in client.devices
                if not device.is_coordinator
            ]
        result: dict[str, object] = {"devices": devices}
        if hue is not None:
            async with Hueify(
                bridge_ip=hue.bridge_ip, app_key=hue.app_key.get_secret_value()
            ) as bridge:
                lights = await bridge.lights.list()
                scenes = await bridge.scenes.list()
                result["lights"] = [
                    {"name": lgt.metadata.name, "id": str(lgt.id)} for lgt in lights.data
                ]
                result["scenes"] = [
                    {"name": scene.metadata.name, "hue_scene_id": str(scene.id)}
                    for scene in scenes.data
                ]
        return result
    except (Z2MError, HueifyError, httpx2.HTTPError) as exc:
        raise ValueError(f"Device discovery failed ({type(exc).__name__})") from exc
