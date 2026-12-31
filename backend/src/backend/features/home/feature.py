from fastapi_canon import Feature

from .infrastructure.background import home_lifespan
from .infrastructure.provider import HomeProvider
from .presentation.routers import router

feature = Feature(
    name="home",
    routers=[router],
    providers=[HomeProvider],
    lifespan=home_lifespan,
)
