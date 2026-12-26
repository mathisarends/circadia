from fastapi_canon import Feature

from .infrastructure.background import home_background, home_lifespan
from .infrastructure.di import HomeProvider
from .presentation import router

feature = Feature(
    name="home",
    routers=[router],
    providers=[HomeProvider],
    jobs=[home_background],
    lifespan=home_lifespan,
)
