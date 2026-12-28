from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_canon import Composition, ErrorOptions
from fastapi_canon.integrations import Logging, RequestLogging
from starlette.middleware import Middleware

from .env import EnvSettings
from .features.home.feature import feature as home_feature
from .features.home.infrastructure.background import home_background
from .features.timeline.feature import feature as timeline_feature
from .presentation import health


def create_app() -> FastAPI:
    app = FastAPI(
        title="Circadia API", description="Keeps the home a Circadia frontend shows"
    )
    _mount_health_outside_the_versioned_api(app)
    return _composition(EnvSettings()).build(app)


def _mount_health_outside_the_versioned_api(app: FastAPI) -> None:
    app.include_router(health.router)


def _composition(env: EnvSettings) -> Composition:
    cors = Middleware(
        CORSMiddleware,
        allow_origins=[env.frontend_base_url],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    return Composition(
        service="circadia-backend",
        features=[home_feature, timeline_feature],
        background=[home_background],
        errors=ErrorOptions(
            type_base="https://github.com/mathisarends/circadia/problems"
        ),
        logging=Logging(
            format="console",
            level=env.log_level,
            overrides={"fastapi_canon.operations": "WARNING"},
            requests=RequestLogging(exclude_success=["/health"]),
        ),
        prefix="/api/v1",
        middleware=[cors],
    )
