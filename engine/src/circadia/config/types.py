from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    WithJsonSchema,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema, PydanticCustomError, core_schema

_NAME = "^[a-z][a-z0-9_-]*$"
_CLOCK = "^([01][0-9]|2[0-3]):[0-5][0-9]$"
_ADDRESS = "^0x[0-9a-f]{16}$"
_COLOR = "^#[0-9a-fA-F]{6}$"
_DURATION = r"^([0-9]+(?:\.[0-9]+)?)(ms|s|m|h)$"
_SCHEDULE_KEY = f"{_NAME}|{_CLOCK}"
_PHASE_START = f"^sunrise$|^sunset$|{_CLOCK}"
_UNIT_SECONDS = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}
_DURATION_ADVICE = "Write a duration with its unit, for example 30s, 5m or 200ms."
_LABEL_SCHEMA = {"type": "string", "minLength": 1}

type Name = Annotated[
    str,
    BeforeValidator(
        _text(_NAME, "Names start with a lower-case letter, then a-z, 0-9, _ or -.")
    ),
    WithJsonSchema({"type": "string", "pattern": _NAME}),
]
type Address = Annotated[
    str,
    BeforeValidator(
        _text(
            _ADDRESS,
            'Write the IEEE address in quotes, for example "0x00158d0001a2b3c4".',
        )
    ),
    WithJsonSchema({"type": "string", "pattern": _ADDRESS}),
]
type Label = Annotated[
    str,
    BeforeValidator(
        _text(r"\S(.*\S)?", "Write the name as Hue or Zigbee2MQTT shows it.")
    ),
    WithJsonSchema(_LABEL_SCHEMA),
]
type HueId = Annotated[UUID, WithJsonSchema(_LABEL_SCHEMA)]
type ZigbeeId = Annotated[Address, WithJsonSchema(_LABEL_SCHEMA)]
type Color = Annotated[
    str,
    BeforeValidator(_text(_COLOR, 'Write the color in quotes, for example "#FF914D".')),
    WithJsonSchema({"type": "string", "pattern": _COLOR}),
]
type Percent = Annotated[
    float,
    BeforeValidator(_number("Use a number from 0 to 100.", 100)),
    WithJsonSchema({"type": "number", "minimum": 0, "maximum": 100}),
]
type Lux = Annotated[
    float,
    BeforeValidator(_number("Use a light level of 0 lux or more.")),
    WithJsonSchema({"type": "number", "minimum": 0}),
]
type Duration = Annotated[
    float,
    BeforeValidator(_seconds),
    WithJsonSchema({"type": "string", "pattern": _DURATION}),
]
type Wait = Annotated[
    float,
    BeforeValidator(_positive_seconds),
    WithJsonSchema({"type": "string", "pattern": _DURATION}),
]
type Release = Annotated[
    float | Literal["until_empty"],
    BeforeValidator(_release),
    WithJsonSchema(
        {"anyOf": [{"const": "until_empty"}, {"type": "string", "pattern": _DURATION}]}
    ),
]
type ScheduleKey = Annotated[
    str,
    BeforeValidator(
        _text(_SCHEDULE_KEY, "Use a phase name or a local time such as 22:00.")
    ),
    WithJsonSchema({"type": "string", "pattern": _SCHEDULE_KEY}),
]
type PhaseStart = Annotated[
    str,
    BeforeValidator(
        _text(_PHASE_START, "Use a local time such as 22:00, sunrise or sunset.")
    ),
    WithJsonSchema({"type": "string", "pattern": _PHASE_START}),
]


class Model(BaseModel):
    """One mapping in a YAML file. Unknown keys are errors."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    def inherit(self, base: Model) -> Self:
        inherited = {}
        for name in base.model_fields_set:
            value = getattr(base, name)
            if name in self.model_fields_set:
                value = _merge(value, getattr(self, name))
            inherited[name] = value
        return self.model_copy(update=inherited)


@dataclass(frozen=True, slots=True)
class Shorthand:
    key: str

    def __get_pydantic_core_schema__(
        self, source: object, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        return core_schema.no_info_before_validator_function(
            self._expand, handler(source)
        )

    def __get_pydantic_json_schema__(
        self, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        in_full = handler(schema)
        properties = handler.resolve_ref_schema(in_full)["properties"]
        return {"anyOf": [in_full, properties[self.key]]}

    def _expand(self, value: object) -> object:
        return {self.key: value} if isinstance(value, str) else value


def is_clock(value: str) -> bool:
    return re.fullmatch(_CLOCK, value) is not None


def advise(text: str) -> PydanticCustomError:
    return PydanticCustomError("advice", "{advice}", {"advice": text})


def duration(seconds: float) -> str:
    unit = next(
        (unit for unit in ("h", "m") if seconds % _UNIT_SECONDS[unit] == 0), "s"
    )
    if seconds == 0:
        unit = "s"
    elif seconds < 1:
        unit = "ms"
    return f"{round(seconds / _UNIT_SECONDS[unit], 3):g}{unit}"


def _merge(base: object, own: object) -> object:
    if isinstance(base, Model) and isinstance(own, Model):
        return own.inherit(base)
    if isinstance(base, dict) and isinstance(own, dict):
        merged = dict(base)
        for key, value in own.items():
            merged[key] = _merge(base[key], value) if key in base else value
        return merged
    return own


def _text(pattern: str, advice: str) -> Callable[[object], object]:
    def check(value: object) -> object:
        if isinstance(value, str) and re.fullmatch(pattern, value):
            return value
        raise advise(advice)

    return check


def _number(advice: str, highest: float = float("inf")) -> Callable[[object], object]:
    def check(value: object) -> object:
        is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if is_number and 0 <= value <= highest:
            return float(value)
        raise advise(advice)

    return check


def _release(value: object) -> object:
    if value == "until_empty":
        return value
    try:
        return _positive_seconds(value)
    except PydanticCustomError:
        raise advise("Use until_empty or a duration such as 2h.") from None


def _positive_seconds(value: object) -> float:
    seconds = _seconds(value)
    if seconds > 0:
        return seconds
    raise advise("Use a duration longer than 0s.")


def _seconds(value: object) -> float:
    if isinstance(value, str) and (match := re.fullmatch(_DURATION, value)):
        return float(match[1]) * _UNIT_SECONDS[match[2]]
    raise advise(_DURATION_ADVICE)
