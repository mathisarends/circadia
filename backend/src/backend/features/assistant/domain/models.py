from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True, slots=True)
class Room:
    id: str
    name: str
    heating: bool
    climate_sensor: bool


@dataclass(frozen=True, slots=True)
class Device:
    room: str
    alias: str
    kind: Literal["lamp", "sensor", "thermostat"]
    detects: str | None = None
    area: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class TemperatureReport:
    room: str
    temperature: float | None = None
    source: str | None = None
    measured_at: datetime | None = None
    target_temperature: float | None = None
    mode: str | None = None
    override_until: datetime | None = None
    control: bool | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Receipt:
    room: str
    control: bool
    status: Literal["published"] = "published"
