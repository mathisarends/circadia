from fastapi_canon import Feature
from fastapi_canon.integrations import FeatureIntegrations

from backend.features.home.infrastructure.di import HomeProvider
from backend.features.home.infrastructure.orm import HomeRow
from backend.features.home.presentation import home_router

feature = Feature(
    name="home",
    routers=[home_router],
    providers=[HomeProvider],
    integrations=FeatureIntegrations(tables=[HomeRow]),
)
