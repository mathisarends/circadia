import asyncio
import sys
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.features.home.application import ClimateReports
from backend.features.home.domain import RoomClimate
from circadia.adapters.diagnostics import read_room
from circadia.config import MqttSettings
from circadia.domain import INDOOR_MAX_AGE, Advice

from .files import HomeFiles


class _Measurement(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)
    temperature: float | None = Field(ge=-50, le=80)
    humidity: float | None = Field(ge=0, le=100)
    advice: Advice


class EngineClimate(ClimateReports):
    def __init__(self, files: HomeFiles) -> None:
        self._files = files

    async def latest(self) -> dict[str, RoomClimate] | None:
        rooms = self._files.climate_rooms
        climate = await _read_climate(rooms)
        return climate if rooms == self._files.climate_rooms else None


async def _read_climate(rooms: tuple[str, ...]) -> dict[str, RoomClimate]:
    if not rooms:
        return {}
    if sys.platform == "win32" and not isinstance(
        asyncio.get_running_loop(), asyncio.SelectorEventLoop
    ):
        return await asyncio.to_thread(_with_selector, rooms)
    return await _read_all(rooms)


def _with_selector(rooms: tuple[str, ...]) -> dict[str, RoomClimate]:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        return runner.run(_read_all(rooms))


async def _read_all(rooms: tuple[str, ...]) -> dict[str, RoomClimate]:
    requests = [_read_room(room) for room in rooms]
    readings = await asyncio.gather(*requests)
    return {
        room: value
        for room, value in zip(rooms, readings, strict=True)
        if value is not None
    }


async def _read_room(room: str) -> RoomClimate | None:
    try:
        report = await read_room(room, MqttSettings())
        observed = datetime.fromisoformat(report["observed_at"])
        age = (datetime.now(UTC) - observed).total_seconds()
        if not -30 <= age < INDOOR_MAX_AGE:
            return None
        reading = _Measurement.model_validate(report.get("climate"))
    except (ValueError, KeyError, TypeError, OSError):
        return None
    return RoomClimate(reading.temperature, reading.humidity, reading.advice.value)
