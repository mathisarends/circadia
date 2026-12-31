from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import replace

from fastapi_canon import Background, Inject, ref

from backend.env import EnvSettings
from backend.features.home.application import ClimateReports, LiveHome, OutsideWorld

background = Background()


@background.every(seconds=1)
async def keep_up(live: Inject[LiveHome], world: Inject[OutsideWorld]) -> None:
    await live.reload()
    world.advance()


@asynccontextmanager
async def home_lifespan(live: Inject[LiveHome]) -> AsyncGenerator[None]:
    await live.load()
    yield


@background.every(seconds=ref(EnvSettings).climate_interval_seconds)
async def _climate(live: Inject[LiveHome], reports: Inject[ClimateReports]) -> None:
    climate = await reports.latest()
    if climate is not None:
        live.report(replace(live.home, climate=climate))
