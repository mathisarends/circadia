from typing import Any

from circadia.config.home import Home
from circadia.config.types import duration

_DRAFT = "https://json-schema.org/draft/2020-12/schema"
_DURATION_TYPES = ("#/$defs/Duration", "#/$defs/Wait")


def home_schema() -> dict[str, Any]:
    return _readable(Home.model_json_schema())


def _readable(schema: dict[str, Any]) -> dict[str, Any]:
    for definition in schema["$defs"].values():
        for entry in definition.get("properties", {}).values():
            repeats_inner_defaults = isinstance(entry.get("default"), dict)
            if entry.get("$ref") in _DURATION_TYPES and "default" in entry:
                entry["default"] = duration(entry["default"])
            elif repeats_inner_defaults:
                del entry["default"]
    del schema["properties"]["defaults"]["default"]
    return {"$schema": _DRAFT, **schema, "title": "Circadia home"}
