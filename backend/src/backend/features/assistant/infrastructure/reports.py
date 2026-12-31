from collections.abc import Mapping
from datetime import UTC, datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from backend.features.assistant.domain import TemperatureReport
from circadia.domain import INDOOR_MAX_AGE


class _Reading(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)
    temperature: float | None = Field(ge=-50, le=80)


class _Climate(_Reading):
    temperature_at: AwareDatetime | None = None


class RoomState(BaseModel):
    observed_at: AwareDatetime
    climate: _Climate


class _Thermostat(_Reading):
    online: bool
    measured_at: AwareDatetime | None


class HeatingState(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)
    target_temperature: float
    mode: str
    override_until: AwareDatetime | None
    control: bool
    thermostats: Mapping[str, _Thermostat]


def report(
    room: str,
    sensor: str | None,
    state: RoomState | None,
    *,
    heating: HeatingState | None,
) -> TemperatureReport:
    now = datetime.now(UTC)
    value = source = measured_at = None
    if state is not None:
        at = state.climate.temperature_at or state.observed_at
        if state.climate.temperature is not None and _fresh(now, at):
            value = state.climate.temperature
            source = sensor
            measured_at = state.climate.temperature_at
    if value is None and heating is not None:
        for name, valve in heating.thermostats.items():
            stamp = valve.measured_at
            if not valve.online or valve.temperature is None or stamp is None:
                continue
            if _fresh(now, stamp) and (measured_at is None or stamp > measured_at):
                value, source, measured_at = valve.temperature, name, stamp
    return TemperatureReport(
        room=room,
        temperature=value,
        source=source,
        measured_at=measured_at,
        target_temperature=heating.target_temperature if heating else None,
        mode=heating.mode if heating else None,
        override_until=heating.override_until if heating else None,
        control=heating.control if heating else None,
    )


def _fresh(now: datetime, at: datetime) -> bool:
    return -30 <= (now - at).total_seconds() < INDOOR_MAX_AGE
