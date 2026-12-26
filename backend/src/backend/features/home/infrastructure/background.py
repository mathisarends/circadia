from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import replace

from fastapi_canon import Background, Inject

from backend.env import EnvSettings
from backend.features.home.application import LiveHome

from .climate import read_climate
from .files import HomeFiles
from .simulation import SimulatedHouse

home_background = Background()


@home_background.every(seconds=1)
async def _keep_up(live: Inject[LiveHome], house: Inject[SimulatedHouse]) -> None:
    await live.reload()
    house.advance()


@asynccontextmanager
async def home_lifespan(live: Inject[LiveHome]) -> AsyncGenerator[None]:
    await live.load()
    yield


def _climate_interval(settings: Inject[EnvSettings]) -> float | None:
    return 30 if settings.live_climate else None


@home_background.every(seconds=_climate_interval)
async def _climate(live: Inject[LiveHome], files: Inject[HomeFiles]) -> None:
    rooms = files.climate_rooms
    climate = await read_climate(rooms)
    if rooms == files.climate_rooms:
        live.report(replace(live.home, climate=climate))
