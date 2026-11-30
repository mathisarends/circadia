import dataclasses
import json
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel

from circadia.domain import ApplyScene, TurnOff


def encode(obj: object) -> str:
    def normalize(value: object) -> object:
        if isinstance(value, ApplyScene):
            value = _ApplyScenePayload(scene=value.scene)
        elif isinstance(value, TurnOff):
            value = _TurnOffPayload()
        if isinstance(value, BaseModel):
            return value.model_dump(mode="json")
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            return {field.name: getattr(value, field.name) for field in dataclasses.fields(value)}
        if isinstance(value, Mapping):
            return dict(value)
        if isinstance(value, frozenset):
            return sorted(value)
        raise TypeError(type(value).__name__)

    return json.dumps(obj, default=normalize, allow_nan=False, separators=(",", ":"))


class _ApplyScenePayload(BaseModel):
    action: Literal["apply_scene"] = "apply_scene"
    scene: str


class _TurnOffPayload(BaseModel):
    action: Literal["turn_off"] = "turn_off"
    scene: None = None
