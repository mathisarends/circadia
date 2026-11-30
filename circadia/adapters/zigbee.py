"""Translate Zigbee2MQTT discovery, telemetry and Circadia intents."""

import json
from math import isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter

from circadia.config import Config, Sensor
from circadia.domain import Availability, Event, Intent, Report

type Delivery = tuple[str, Event]


class Device(BaseModel):
    friendly_name: str
    ieee_address: str


class Status(BaseModel):
    state: Literal["online", "offline"]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["scene", "set_override", "clear_override"]
    scene: str | None = None


_DEVICE_LIST_ADAPTER = TypeAdapter(list[Device])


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
        if topic == "zigbee2mqtt/bridge/devices":
            return self._discover(data)
        if topic == "zigbee2mqtt/bridge/state":
            online = Status.model_validate_json(data).state == "online"
            if not online:
                self._pending_availability.clear()
            return [(room, Availability(None, online)) for room in self._rooms]
        if topic.startswith("circadia/"):
            return self._decode_intent(topic, data, retained)
        if not topic.startswith("zigbee2mqtt/"):
            return []
        name = topic.removeprefix("zigbee2mqtt/")
        if name.endswith("/availability"):
            name = name.removesuffix("/availability")
            online = Status.model_validate_json(data).state == "online"
            address = self._addresses_by_name.get(name)
            if address is not None:
                return [(self._sensors[address][0], Availability(address, online))]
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
        report = Report(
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
            (self._sensors[address][0], Availability(address, False))
            for name, address in self._addresses_by_name.items()
            if addresses_by_name.get(name) != address
        ]
        self._addresses_by_name = addresses_by_name
        for name, online in self._pending_availability.items():
            address = addresses_by_name.get(name)
            if address is not None:
                changes.append((self._sensors[address][0], Availability(address, online)))
        self._pending_availability.clear()
        return changes

    def _decode_intent(self, topic: str, data: bytes, retained: bool) -> list[Delivery]:
        parts = topic.split("/")
        if retained or len(parts) != 4 or parts[1] != "rooms" or parts[3] != "intent":
            return []
        room = parts[2]
        if room not in self._rooms:
            raise ValueError(f"Unknown room {room}")
        request = Request.model_validate_json(data)
        if request.action == "scene" and request.scene not in self._scenes:
            raise ValueError("Unknown scene")
        if request.action != "scene" and request.scene is not None:
            raise ValueError("Unexpected scene")
        return [(room, Intent(request.action, request.scene))]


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
