from fastapi_canon import Feature

from .infrastructure.background import home_background, home_lifespan
from .infrastructure.di import HomeProvider
from .presentation import home, live, simulation

feature = Feature(
    name="home",
    routers=[home.router, simulation.router],
    sockets=[live.socket],
    providers=[HomeProvider],
    background=[home_background],
    lifespan=home_lifespan,
)
