from fastapi_canon import Feature

from .infrastructure.background import home_background, home_lifespan
from .infrastructure.di import HomeProvider
from .presentation import home_router, live_socket, simulation_router

feature = Feature(
    name="home",
    routers=[home_router, simulation_router],
    sockets=[live_socket],
    providers=[HomeProvider],
    background=[home_background],
    lifespan=home_lifespan,
)
