"""Translate Zigbee2MQTT discovery, telemetry and Circadia intents."""

import json
from math import isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter

from circadia.config import Config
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


def number(payload: dict[str, object], key: str, max_value: float = float("inf")) -> float | None:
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


class Router:
    def __init__(self, config: Config) -> None:
        self.rooms = config.rooms
        self.scenes = config.scenes
        self.sensors = {
            address: (name, sensor)
            for name, room in config.rooms.items()
            for address, sensor in room.sensors.items()
        }
        self.names: dict[str, str] = {}
        self.pending: dict[str, bool] = {}

    def discovery(self, data: bytes) -> list[Delivery]:
        devices = TypeAdapter(list[Device]).validate_json(data)
        names = {
            d.friendly_name: d.ieee_address.lower()
            for d in devices
            if d.ieee_address.lower() in self.sensors
        }
        changes: list[Delivery] = [
            (self.sensors[address][0], Availability(address, False))
            for name, address in self.names.items()
            if names.get(name) != address
        ]
        self.names = names
        for name, online in self.pending.items():
            if name in names:
                address = names[name]
                changes.append((self.sensors[address][0], Availability(address, online)))
        self.pending.clear()
        return changes

    def decode(self, topic: str, data: bytes, retained: bool = False) -> list[Delivery]:
        if topic == "zigbee2mqtt/bridge/devices":
            return self.discovery(data)
        if topic == "zigbee2mqtt/bridge/state":
            online = Status.model_validate_json(data).state == "online"
            if not online:
                self.pending.clear()
            return [(room, Availability(None, online)) for room in self.rooms]
        if topic.startswith("circadia/"):
            return self.intent(topic, data, retained)
        if not topic.startswith("zigbee2mqtt/"):
            return []
        name = topic.removeprefix("zigbee2mqtt/")
        if name.endswith("/availability"):
            name = name.removesuffix("/availability")
            online = Status.model_validate_json(data).state == "online"
            if name in self.names:
                address = self.names[name]
                return [(self.sensors[address][0], Availability(address, online))]
            # A device's new name can arrive before the updated inventory.
            self.pending[name] = online
            return []
        if retained or name not in self.names:
            return []
        address = self.names[name]
        room, sensor = self.sensors[address]
        payload = json.loads(data)
        if not isinstance(payload, dict):
            raise ValueError("Expected a telemetry object")
        active = payload.get(sensor.field)
        if sensor.field in payload and not isinstance(active, bool):
            raise ValueError(f"Expected boolean {sensor.field}")
        report = Report(
            address,
            active,
            number(payload, sensor.lux_field),
            number(payload, sensor.battery_field, 100),
        )
        return [(room, report)]

    def intent(self, topic: str, data: bytes, retained: bool) -> list[Delivery]:
        parts = topic.split("/")
        if retained or len(parts) != 4 or parts[1] != "rooms" or parts[3] != "intent":
            return []
        room = parts[2]
        if room not in self.rooms:
            raise ValueError(f"Unknown room {room}")
        request = Request.model_validate_json(data)
        if request.action == "scene" and request.scene not in self.scenes:
            raise ValueError("Unknown scene")
        if request.action != "scene" and request.scene is not None:
            raise ValueError("Unexpected scene")
        return [(room, Intent(request.action, request.scene))]
