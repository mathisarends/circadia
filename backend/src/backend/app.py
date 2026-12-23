from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_canon import Composition, ErrorOptions
from fastapi_canon.integrations import AppIntegrations
from fastapi_canon.logging import Logging, RequestLogging
from starlette.middleware import Middleware

from backend.env import EnvSettings
from backend.features.health.feature import feature as health_feature
from backend.features.health.presentation import health_router
from backend.features.home.feature import feature as home_feature
from backend.platform.database.di import create_database
from backend.platform.database.settings import DatabaseSettings

_FEATURES = (health_feature, home_feature)


def create_app() -> FastAPI:
    app = FastAPI(title="Circadia API", description="Keeps the home a Circadia frontend shows")
    _mount_health_outside_the_versioned_api(app)
    return _composition(EnvSettings()).build(app)


def _mount_health_outside_the_versioned_api(app: FastAPI) -> None:
    app.include_router(health_router)


def _composition(env: EnvSettings) -> Composition:
    cors = Middleware(
        CORSMiddleware,
        allow_origins=[env.frontend_base_url],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    return Composition(
        service="circadia-backend",
        features=_FEATURES,
        integrations=AppIntegrations(database=create_database(DatabaseSettings())),
        errors=ErrorOptions(type_base="https://github.com/mathisarends/circadia/problems"),
        logging=Logging(
            format="console",
            level=env.log_level,
            requests=RequestLogging(exclude_success=["/health", "/readiness"]),
        ),
        prefix="/api/v1",
        middleware=[cors],
    )
