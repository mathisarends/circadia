from fastapi_canon import Inject, gate
from starlette.requests import HTTPConnection

from backend.env import EnvSettings
from backend.features.home.presentation.errors import FORBIDDEN_ORIGIN_ERROR


@gate(denied=FORBIDDEN_ORIGIN_ERROR)
async def trusted_origin(
    connection: HTTPConnection, settings: Inject[EnvSettings]
) -> bool:
    is_browser = "origin" in connection.headers
    return not is_browser or connection.headers["origin"] == settings.frontend_base_url
