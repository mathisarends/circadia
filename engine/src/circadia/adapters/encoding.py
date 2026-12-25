import dataclasses
import json
from collections.abc import Mapping
from datetime import datetime
from typing import NotRequired, TypedDict

from pydantic import BaseModel

from circadia.domain import ApplyScene, Dim, LightCommand, RestoreManual, TurnOff, Undim


class CommandPayload(TypedDict):
    action: str
    scene: str | None
    transition_seconds: NotRequired[float]
    lights: NotRequired[list[str]]
    protected: NotRequired[list[str]]
    restore: NotRequired[list[str]]
    zones: NotRequired[dict[str, dict[str, str]]]
    only: NotRequired[list[str]]
    brightness: NotRequired[float]
    kelvin: NotRequired[int]
    share: NotRequired[float]


def command_payload(command: LightCommand) -> CommandPayload:
    payload = _action_payload(command)
    if command.transition_seconds:
        payload["transition_seconds"] = command.transition_seconds
    return payload


def encode(obj: object) -> str:
    def normalize(value: object) -> object:
        match value:
            case ApplyScene() | RestoreManual() | TurnOff() | Dim() | Undim():
                return command_payload(value)
            case BaseModel():
                return value.model_dump(mode="json")
            case datetime():
                return value.isoformat()
            case _ if dataclasses.is_dataclass(value) and not isinstance(value, type):
                fields = dataclasses.fields(value)
                return {field.name: getattr(value, field.name) for field in fields}
            case Mapping():
                return dict(value)
            case frozenset():
                return sorted(value)
        raise TypeError(type(value).__name__)

    return json.dumps(obj, default=normalize, allow_nan=False, separators=(",", ":"))


def _action_payload(command: LightCommand) -> CommandPayload:
    match command:
        case ApplyScene():
            return _scene_payload(command)
        case RestoreManual():
            lights = sorted(command.lights)
            return {"action": "restore_manual", "scene": None, "lights": lights}
        case Dim():
            return {"action": "dim", "scene": None, "share": command.brightness_share}
        case Undim():
            return {"action": "undim", "scene": None}
        case TurnOff():
            return {"action": "turn_off", "scene": None}


def _scene_payload(command: ApplyScene) -> CommandPayload:
    payload: CommandPayload = {"action": "apply_scene", "scene": command.scene}
    if command.levels:
        payload["brightness"] = command.levels.brightness
        payload["kelvin"] = command.levels.kelvin
    if command.protected:
        payload["protected"] = sorted(command.protected)
    if command.restore:
        payload["restore"] = sorted(command.restore)
    if command.zones:
        payload["zones"] = {
            choice.light: {"rule": choice.rule, "scene": choice.scene}
            for choice in command.zones
        }
    if command.only:
        payload["only"] = sorted(command.only)
    return payload
