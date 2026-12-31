from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_canon import Application, ErrorOptions
from fastapi_canon.integrations.logging import JobLogging, Logging, RequestLogging
from starlette.middleware import Middleware

from .env import EnvSettings
from .features.assistant.feature import feature as assistant_feature, mcp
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
    return _application(EnvSettings()).build(app)


def _mount_health_outside_the_versioned_api(app: FastAPI) -> None:
    app.include_router(health.router)


def _application(env: EnvSettings) -> Application:
    cors = Middleware(
        CORSMiddleware,
        allow_origins=[env.frontend_base_url],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    return Application(
        service="circadia-backend",
        features=[home_feature, timeline_feature, assistant_feature],
        background=[home_background],
        errors=ErrorOptions(
            type_base="https://github.com/mathisarends/circadia/problems"
        ),
        integrations=[
            Logging(
                format="console",
                level=env.log_level,
                requests=RequestLogging(
                    exclude_success=[health.get], server_error="ERROR"
                ),
                jobs=JobLogging(exclude_success=[keep_up], slow_ms=_SLOW_JOB_MS),
            ),
            mcp(env),
        ],
        prefix="/api/v1",
        middleware=[cors],
    )
