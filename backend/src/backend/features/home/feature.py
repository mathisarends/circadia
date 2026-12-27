from fastapi_canon import Feature

from .infrastructure.background import home_lifespan
from .infrastructure.di import HomeProvider
from .presentation import router

feature = Feature(
    name="home",
    routers=[router],
    providers=[HomeProvider],
    lifespan=home_lifespan,
)
