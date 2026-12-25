from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ThermostatReportEvent:
    thermostat: str
    temperature: float | None = None
    switched_off: bool | None = None
    local_temperature: float | None = None


@dataclass(frozen=True, slots=True)
class ThermostatAvailabilityEvent:
    thermostat: str
    online: bool


@dataclass(frozen=True, slots=True)
class BridgeAvailabilityEvent:
    online: bool


@dataclass(frozen=True, slots=True)
class PresenceEvent:
    home: bool | None


@dataclass(frozen=True, slots=True)
class TickEvent:
    pass


type Event = (
    ThermostatReportEvent
    | ThermostatAvailabilityEvent
    | BridgeAvailabilityEvent
    | PresenceEvent
    | TickEvent
)
