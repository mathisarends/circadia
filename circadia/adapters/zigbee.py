"""Translate Zigbee2MQTT discovery, telemetry and Circadia intents."""

import json
from enum import StrEnum
from math import isfinite
from typing import TypedDict

from pydantic import BaseModel, ConfigDict, TypeAdapter

from circadia.adapters.topics import MqttTopic
from circadia.config import Config, Sensor
from circadia.domain import (
    Event,
    PauseAutomaticScenesEvent,
    ResumeAutomaticScenesEvent,
    SceneRequestedEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    ZigbeeBridgeAvailabilityEvent,
)

type Delivery = tuple[str, Event]


class Device(BaseModel):
    friendly_name: str
    ieee_address: str


class _AvailabilityState(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"


class _AvailabilityPayload(TypedDict):
    state: _AvailabilityState


class _IntentAction(StrEnum):
    SCENE = "scene"
    PAUSE_AUTOMATIC_SCENES = "set_override"
    RESUME_AUTOMATIC_SCENES = "clear_override"


class _IntentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: _IntentAction
    scene: str | None = None


_DEVICE_LIST_ADAPTER = TypeAdapter(list[Device])
_AVAILABILITY_ADAPTER = TypeAdapter(_AvailabilityPayload)


class Router:
    def __init__(self, config: Config) -> None:
        self._rooms = config.rooms
        self._scenes = config.scenes
        self._sensors: dict[str, tuple[str, Sensor]] = {}
        for name, room in config.rooms.items():
            for address, sensor in room.sensors.items():
                self._sensors[address] = (name, sensor)
        self._addresses_by_name: dict[str, str] = {}
        self._pending_availability: dict[str, bool] = {}

    def decode(self, topic: str, data: bytes, retained: bool = False) -> list[Delivery]:
        if topic == MqttTopic.BRIDGE_DEVICES:
            return self._discover(data)
        if topic == MqttTopic.BRIDGE_STATE:
            online = _is_online(data)
            if not online:
                self._pending_availability.clear()
            return [(room, ZigbeeBridgeAvailabilityEvent(online)) for room in self._rooms]
        if topic.startswith(MqttTopic.ROOM_PREFIX):
            return self._decode_intent(topic.removeprefix(MqttTopic.ROOM_PREFIX), data, retained)
        if not topic.startswith(MqttTopic.ZIGBEE_PREFIX):
            return []
        name = topic.removeprefix(MqttTopic.ZIGBEE_PREFIX)
        if name.endswith(MqttTopic.AVAILABILITY_SUFFIX):
            name = name.removesuffix(MqttTopic.AVAILABILITY_SUFFIX)
            online = _is_online(data)
            address = self._addresses_by_name.get(name)
            if address is not None:
                return [(self._sensors[address][0], SensorAvailabilityEvent(address, online))]
            # A device's new name can arrive before the updated inventory.
            self._pending_availability[name] = online
            return []
        address = self._addresses_by_name.get(name)
        if retained or address is None:
            return []
        room, sensor = self._sensors[address]
        payload = json.loads(data)
        if not isinstance(payload, dict):
            raise ValueError("Expected a telemetry object")
        active = payload.get(sensor.field)
        if sensor.field in payload and not isinstance(active, bool):
            raise ValueError(f"Expected boolean {sensor.field}")
        report = SensorReportEvent(
            sensor=address,
            active=active,
            lux=_number(payload, sensor.lux_field),
            battery=_number(payload, sensor.battery_field, max_value=100),
        )
        return [(room, report)]

    def _discover(self, data: bytes) -> list[Delivery]:
        devices = _DEVICE_LIST_ADAPTER.validate_json(data)
        addresses_by_name = {}
        for device in devices:
            address = device.ieee_address.lower()
            if address in self._sensors:
                addresses_by_name[device.friendly_name] = address
        changes: list[Delivery] = [
            (self._sensors[address][0], SensorAvailabilityEvent(address, False))
            for name, address in self._addresses_by_name.items()
            if addresses_by_name.get(name) != address
        ]
        self._addresses_by_name = addresses_by_name
        for name, online in self._pending_availability.items():
            address = addresses_by_name.get(name)
            if address is not None:
                changes.append(
                    (self._sensors[address][0], SensorAvailabilityEvent(address, online))
                )
        self._pending_availability.clear()
        return changes

    def _decode_intent(self, room_topic: str, data: bytes, retained: bool) -> list[Delivery]:
        if retained or not room_topic.endswith(MqttTopic.INTENT_SUFFIX):
            return []
        room = room_topic.removesuffix(MqttTopic.INTENT_SUFFIX)
        if "/" in room:
            return []
        if room not in self._rooms:
            raise ValueError(f"Unknown room {room}")
        request = _IntentRequest.model_validate_json(data)
        if request.action is _IntentAction.SCENE:
            if request.scene is None or request.scene not in self._scenes:
                raise ValueError("Unknown scene")
            return [(room, SceneRequestedEvent(request.scene))]
        if request.scene is not None:
            raise ValueError("Unexpected scene")
        if request.action is _IntentAction.PAUSE_AUTOMATIC_SCENES:
            return [(room, PauseAutomaticScenesEvent())]
        return [(room, ResumeAutomaticScenesEvent())]


def _is_online(data: bytes) -> bool:
    payload = _AVAILABILITY_ADAPTER.validate_json(data)
    return payload["state"] is _AvailabilityState.ONLINE


def _number(
    payload: dict[str, object], key: str, *, max_value: float = float("inf")
) -> float | None:
    if key not in payload:
        return None
    value = payload[key]
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not 0 <= value <= max_value
        or not isfinite(value)
    ):
        raise ValueError(f"Invalid numeric field {key}")
    return float(value)
