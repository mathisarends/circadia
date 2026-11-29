"""Validated YAML configuration loading."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, field_validator

from ambient_light_engine.domain.models import RoomConfig, Scene, SensorKind


class SceneConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    brightness: int = Field(ge=1, le=254)
    color_temperature: int = Field(ge=153, le=500)


class RoomFileConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: str
    sensors: dict[str, SensorKind]
    timeout_seconds: PositiveInt = 300
    daylight_threshold_lux: float = Field(default=100, ge=0)
    scenes: dict[str, SceneConfig]
    schedule: dict[str, str]

    @field_validator("schedule")
    @classmethod
    def validate_schedule(cls, schedule: dict[str, str]) -> dict[str, str]:
        if not schedule:
            raise ValueError("schedule must contain at least one time")
        for time in schedule:
            try:
                hour, minute = (int(part) for part in time.split(":"))
            except ValueError as error:
                raise ValueError(f"invalid schedule time: {time}") from error
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError(f"invalid schedule time: {time}")
        return schedule


class EngineFileConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rooms: dict[str, RoomFileConfig]


def load_config(path: Path) -> dict[str, RoomConfig]:
    """Load and validate rooms from YAML, then map to plain domain objects."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    validated = EngineFileConfig.model_validate(raw)
    rooms: dict[str, RoomConfig] = {}
    for room_name, room in validated.rooms.items():
        schedule: list[tuple[int, Scene]] = []
        for time, scene_name in room.schedule.items():
            if scene_name not in room.scenes:
                raise ValueError(
                    f"room {room_name}: schedule references unknown scene {scene_name}"
                )
            hour, minute = (int(part) for part in time.split(":"))
            scene_data = room.scenes[scene_name]
            schedule.append(
                (
                    hour * 60 + minute,
                    Scene(scene_data.name, scene_data.brightness, scene_data.color_temperature),
                )
            )
        schedule.sort(key=lambda entry: entry[0])
        rooms[room_name] = RoomConfig(
            room_name,
            room.target,
            room.sensors,
            room.timeout_seconds,
            room.daylight_threshold_lux,
            tuple(schedule),
        )
    if not rooms:
        raise ValueError("configuration must define at least one room")
    return rooms
