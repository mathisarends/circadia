from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_canon import Application, ErrorOptions
from fastapi_canon.integrations.logging import JobLogging, Logging, RequestLogging
from starlette.middleware import Middleware

from .env import EnvSettings, feature as settings_feature
from .features.home.feature import feature as home_feature
from .features.home.presentation.background import (
    background as home_background,
    keep_up,
)
from .features.timeline.feature import feature as timeline_feature
from .presentation import health

_SLOW_JOB_MS = 1000


def create_app() -> FastAPI:
    app = FastAPI(
        title="Circadia API", description="Keeps the home a Circadia frontend shows"
    )
    _mount_health_outside_the_versioned_api(app)
    return create_application().build(app)


def create_application() -> Application:
    env = EnvSettings()
    cors = Middleware(
        CORSMiddleware,
        allow_origins=[env.frontend_base_url],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    return Application(
        service="circadia-backend",
        features=[settings_feature, home_feature, timeline_feature],
        background=[home_background],
        errors=ErrorOptions(
            type_base="https://github.com/mathisarends/circadia/problems"
        ),
        integrations=[
            Logging(
                format="console",
                level=env.log_level,
                requests=RequestLogging(exclude_success=[health.get]),
                jobs=JobLogging(exclude_success=[keep_up], slow_ms=_SLOW_JOB_MS),
            )
        ],
        prefix="/api/v1",
        middleware=[cors],
    )


def _mount_health_outside_the_versioned_api(app: FastAPI) -> None:
    app.include_router(health.router)
