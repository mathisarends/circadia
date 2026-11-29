"""Domain events, commands, and room configuration models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class SensorKind(StrEnum):
    MOTION = "motion"
    PRESENCE = "presence"
    ILLUMINANCE = "illuminance"


@dataclass(frozen=True, slots=True)
class Scene:
    name: str
    brightness: int
    color_temperature: int


@dataclass(frozen=True, slots=True)
class RoomConfig:
    name: str
    target: str
    sensors: dict[str, SensorKind]
    timeout_seconds: int
    daylight_threshold_lux: float
    schedule: tuple[tuple[int, Scene], ...]

    def scene_at(self, moment: datetime) -> Scene:
        selected = self.schedule[0][1]
        minute = moment.hour * 60 + moment.minute
        for start_minute, scene in self.schedule:
            if start_minute > minute:
                break
            selected = scene
        return selected


@dataclass(frozen=True, slots=True)
class SensorEvent:
    room: str
    sensor_id: str
    kind: SensorKind
    value: bool | float
    at: datetime


@dataclass(frozen=True, slots=True)
class AvailabilityEvent:
    room: str
    sensor_id: str
    available: bool
    at: datetime


@dataclass(frozen=True, slots=True)
class TimerExpired:
    room: str
    generation: int
    at: datetime


@dataclass(frozen=True, slots=True)
class ManualLightChange:
    room: str
    is_on: bool
    at: datetime


DomainEvent = SensorEvent | AvailabilityEvent | TimerExpired | ManualLightChange


@dataclass(frozen=True, slots=True)
class TurnOn:
    room: str
    target: str
    scene: Scene


@dataclass(frozen=True, slots=True)
class TurnOff:
    room: str
    target: str


@dataclass(frozen=True, slots=True)
class ScheduleTimer:
    room: str
    generation: int
    at: datetime


@dataclass(frozen=True, slots=True)
class PublishRoomState:
    room: str
    occupied: bool
    lights_on: bool
    override: bool
    sensor_health: str


DomainCommand = TurnOn | TurnOff | ScheduleTimer | PublishRoomState
