import asyncio
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime

import httpx2
from pydantic import BaseModel, ConfigDict, Field

from circadia.application import Clock, Journal
from circadia.config import Config
from circadia.domain import OUTDOOR_MAX_AGE, AirReportEvent, WeatherSite

_FORECAST = "https://api.open-meteo.com/v1/forecast"
_REFRESH_SECONDS = 900


class Conditions(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True)

    time: int = Field(gt=0)
    temperature_2m: float = Field(ge=-90, le=65)
    relative_humidity_2m: float = Field(ge=0, le=100)


class Forecast(BaseModel):
    model_config = ConfigDict(frozen=True)
    current: Conditions

    def observation(self, local: datetime) -> AirReportEvent:
        current = self.current
        age = local.timestamp() - current.time
        if not -60 <= age < OUTDOOR_MAX_AGE:
            raise ValueError("Outdoor observation out of date")
        return AirReportEvent(
            None,
            temperature=current.temperature_2m,
            humidity=current.relative_humidity_2m,
            temperature_age=max(0, age),
            humidity_age=max(0, age),
        )


class Weather:
    def __init__(
        self,
        clock: Clock,
        journal: Journal,
        deliver: Callable[[str, AirReportEvent], None],
    ) -> None:
        self._clock = clock
        self._journal = journal
        self._deliver = deliver
        self._site: WeatherSite | None = None
        self._rooms: set[str] = set()
        self._changed = asyncio.Event()

    def rebind(self, config: Config) -> None:
        rooms = {
            name for name, room in config.rooms.items() if room.settings.ventilation
        }
        site = config.home.location
        location = (
            WeatherSite(site.latitude, site.longitude) if site and rooms else None
        )
        if rooms != self._rooms or location != self._site:
            self._rooms = rooms
            self._site = location
            self._changed.set()

    async def run(self) -> None:
        while True:
            self._changed.clear()
            if self._site is None:
                await self._changed.wait()
                continue
            try:
                async with httpx2.AsyncClient(timeout=10) as client:
                    await self.refresh(client)
            except (httpx2.HTTPError, OSError, ValueError) as error:
                self._journal.record(
                    "weather_unavailable", "", error=type(error).__name__
                )
            with suppress(TimeoutError):
                await asyncio.wait_for(self._changed.wait(), _REFRESH_SECONDS)

    async def refresh(self, client: httpx2.AsyncClient) -> None:
        site = self._site
        if site is None:
            return
        response = await client.get(
            _FORECAST,
            params={
                "latitude": round(site.latitude, 2),
                "longitude": round(site.longitude, 2),
                "current": "temperature_2m,relative_humidity_2m",
                "timeformat": "unixtime",
            },
        )
        response.raise_for_status()
        report = Forecast.model_validate_json(response.content).observation(
            self._clock.local()
        )
        if site == self._site:
            for room in self._rooms:
                self._deliver(room, report)
