from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from types import MappingProxyType

from circadia.heating.window import Window


@dataclass(frozen=True, slots=True)
class Thermostat:
    temperature: float | None = None
    sent: tuple[float, ...] = ()
    attempts: int = 0
    retry_at: float = 0
    online: bool = True
    switched_off: bool = False
    window: Window = field(default_factory=Window)
    local_temperature: float | None = None
    measured_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Hold:
    temperature: float
    share_at: float
    until: float | None
    phase: datetime | None = None
    remote: bool = False


@dataclass(frozen=True, slots=True)
class Early:
    temperature: float
    until: datetime


@dataclass(frozen=True, slots=True)
class State:
    thermostats: Mapping[str, Thermostat] = field(default_factory=dict)
    bridge_online: bool = False
    answers_until: float = 0
    away: bool = False
    away_at: float | None = None
    hold: Hold | None = None
    early: Early | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "thermostats", MappingProxyType(dict(self.thermostats))
        )

    @property
    def airing(self) -> bool:
        return any(t.window.until is not None for t in self.thermostats.values())

    def thermostat(self, address: str) -> Thermostat:
        return self.thermostats.get(address, Thermostat())

    def with_thermostat(self, address: str, thermostat: Thermostat) -> State:
        return replace(self, thermostats={**self.thermostats, address: thermostat})
