from fastapi_canon import Feature
from fastapi_canon.integrations import FeatureIntegrations

from .infrastructure.di import HomeProvider
from .infrastructure.orm import HomeRow
from .presentation import home_router

feature = Feature(
    name="home",
    routers=[home_router],
    providers=[HomeProvider],
    integrations=FeatureIntegrations(tables=[HomeRow]),
)
