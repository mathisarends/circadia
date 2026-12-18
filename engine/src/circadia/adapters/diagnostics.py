import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import Any, TypedDict

import aiomqtt
import httpx2
from hueify import Hue, HueifyError
from hueify.clip.models import ResourceType
from z2mify import Z2M, Z2MError

from circadia.adapters.mqtt import broker_client
from circadia.adapters.topics import MqttTopic
from circadia.adapters.zigbee import mqtt_transport
from circadia.config import HueSettings, MqttSettings

_TIMEOUT_SECONDS = 10
_DISCOVERY_ID = "circadia-discover"


async def read_room(room: str, settings: MqttSettings) -> dict[str, Any]:
    try:
        async with (
            asyncio.timeout(_TIMEOUT_SECONDS),
            aclosing(room_reports(room, settings)) as stream,
        ):
            return await anext(stream)
    except TimeoutError as exc:
        raise ValueError(f"No live status and state for {room}. Check MQTT access.") from exc


async def room_reports(room: str, settings: MqttSettings) -> AsyncGenerator[dict[str, Any]]:
    topic = f"{MqttTopic.ROOM_PREFIX}{room}{MqttTopic.STATE_SUFFIX}"
    client = broker_client(settings)
    status = None
    state = None
    try:
        async with client:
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
                    yield state
                    state = None
    except aiomqtt.MqttError as exc:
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
            async with Hue(
                bridge_ip=hue.bridge_ip, app_key=hue.app_key.get_secret_value()
            ) as bridge:
                hue_inventory = await _hue_inventory(bridge)
                result.update(hue_inventory)
        return result
    except (Z2MError, HueifyError, httpx2.HTTPError) as exc:
        raise ValueError(f"Device discovery failed ({type(exc).__name__})") from exc


class _HueInventory(TypedDict):
    rooms: list[dict[str, Any]]
    lights: list[dict[str, Any]]
    scenes: list[dict[str, Any]]


async def _hue_inventory(bridge: Hue) -> _HueInventory:
    lights = await bridge.clip.lights.list()
    scenes = await bridge.clip.scenes.list()
    rooms = await bridge.clip.rooms.list()
    if lights.errors or scenes.errors or rooms.errors:
        raise ValueError("Incomplete Hue inventory. Check the bridge and application key.")
    availability = await _availability(bridge)
    members: list[dict[str, Any]] = []
    for room in rooms.data:
        children = {child.rid for child in room.children}
        ids = [
            str(light.id)
            for light in lights.data
            if light.owner.rid in children or light.id in children
        ]
        members.append({"id": str(room.id), "name": room.name, "lights": ids})
    return {
        "rooms": members,
        "lights": [
            {
                "name": light.name,
                "id": str(light.id),
                "available": availability.get(str(light.owner.rid)),
                "dimmable": light.dimming is not None,
                "temperature": light.color_temperature is not None,
            }
            for light in lights.data
        ],
        "scenes": [
            {
                "name": scene.name,
                "hue_scene_id": str(scene.id),
                "room": str(scene.group.rid),
                "lights": [str(entry.target.rid) for entry in scene.actions]
                if all(entry.target.rtype == ResourceType.LIGHT for entry in scene.actions)
                else [],
            }
            for scene in scenes.data
        ],
    }


async def _availability(bridge: Hue) -> dict[str, bool]:
    try:
        links = await bridge.clip.zigbee_connectivity.list()
        links.raise_for_errors()
    except (HueifyError, httpx2.HTTPError, ValueError, OSError):
        return {}
    return {
        str(link.owner.rid): link.status == "connected"
        for link in links.data
        if link.owner is not None
        and link.status in ("connected", "connectivity_issue", "disconnected")
    }
