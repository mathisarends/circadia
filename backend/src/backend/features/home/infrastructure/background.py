from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi_canon import Background, Inject

from backend.features.home.application import LiveHome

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
