from pydantic.json_schema import JsonSchemaValue

from circadia.config.compact import Hardware
from circadia.config.home import Home
from circadia.config.types import duration

_DRAFT = "https://json-schema.org/draft/2020-12/schema"
_DURATION_TYPES = ("#/$defs/Duration", "#/$defs/Wait")


def home_schema() -> JsonSchemaValue:
    schema = Home.model_json_schema()
    hardware = Hardware.model_json_schema()
    definitions = schema["$defs"]
    hardware_definitions = hardware.pop("$defs")
    hardware_definitions.pop("JsonValue", None)
    definitions.update(hardware_definitions)
    room = definitions["HomeRoom"]["properties"]
    equipment = definitions["HueEquipment"]["properties"]
    equipment["lamps"] = room["lamps"]
    room["sensors"] = {
        "oneOf": [
            room["sensors"],
            {"type": "array", "items": {"$ref": "#/$defs/Label"}, "uniqueItems": True},
        ]
    }
    schema["properties"]["hardware"] = hardware
    schema["if"] = {"required": ["hardware"]}
    schema["then"] = _room_constraints(
        {
            "anyOf": [
                {"required": ["hue_room"]},
                {
                    "anyOf": [{"required": ["heating"]}, {"required": ["thermostats"]}],
                    "properties": {"sensors": False},
                },
            ],
            "properties": {
                "sensors": {"type": "array"},
                "lamps": False,
                "hue_scenes": False,
            },
        }
    )
    schema["else"] = _room_constraints({"properties": {"sensors": {"type": "object"}}})
    return _readable(schema)


def _room_constraints(rule: JsonSchemaValue) -> JsonSchemaValue:
    return {"properties": {"rooms": {"additionalProperties": rule}}}


def _readable(schema: JsonSchemaValue) -> JsonSchemaValue:
    for definition in schema["$defs"].values():
        for entry in definition.get("properties", {}).values():
            repeats_inner_defaults = isinstance(entry.get("default"), dict)
            if entry.get("$ref") in _DURATION_TYPES and "default" in entry:
                entry["default"] = duration(entry["default"])
            elif repeats_inner_defaults:
                del entry["default"]
    del schema["properties"]["defaults"]["default"]
    return {"$schema": _DRAFT, **schema, "title": "Circadia home"}
