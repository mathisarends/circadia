import dataclasses
import json
from collections.abc import Mapping
from datetime import datetime
from typing import NotRequired, TypedDict

from pydantic import BaseModel

from circadia.domain import ApplyScene, LightCommand, RestoreManual, TurnOff
from circadia.lighting import Dim, Undim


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
    payload: CommandPayload = {"action": "turn_off", "scene": None}
    if isinstance(command, ApplyScene):
        payload.update(action="apply_scene", scene=command.scene)
        if command.levels:
            payload.update(brightness=command.levels.brightness, kelvin=command.levels.kelvin)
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
    if isinstance(command, RestoreManual):
        payload.update(action="restore_manual", lights=sorted(command.lights))
    if isinstance(command, Dim):
        payload.update(action="dim", share=command.share)
    if isinstance(command, Undim):
        payload["action"] = "undim"
    if command.transition_seconds:
        payload["transition_seconds"] = command.transition_seconds
    return payload


def encode(obj: object) -> str:
    def normalize(value: object) -> object:
        if isinstance(value, ApplyScene | RestoreManual | TurnOff | Dim | Undim):
            return command_payload(value)
        if isinstance(value, BaseModel):
            return value.model_dump(mode="json")
        if isinstance(value, datetime):
            return value.isoformat()
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            return {field.name: getattr(value, field.name) for field in dataclasses.fields(value)}
        if isinstance(value, Mapping):
            return dict(value)
        if isinstance(value, frozenset):
            return sorted(value)
        raise TypeError(type(value).__name__)

    return json.dumps(obj, default=normalize, allow_nan=False, separators=(",", ":"))
