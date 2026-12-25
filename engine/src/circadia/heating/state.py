from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class Thermostat:
    temperature: float | None = None
    sent: tuple[float, ...] = ()
    attempts: int = 0
    retry_at: float = 0
    online: bool = True
    switched_off: bool = False


@dataclass(frozen=True, slots=True)
class Hold:
    temperature: float
    share_at: float
    until: float | None
    phase: datetime | None = None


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

    def thermostat(self, address: str) -> Thermostat:
        return self.thermostats.get(address, Thermostat())

    def with_thermostat(self, address: str, thermostat: Thermostat) -> State:
        return replace(self, thermostats={**self.thermostats, address: thermostat})
