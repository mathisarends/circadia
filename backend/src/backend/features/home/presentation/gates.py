from fastapi_canon import Inject, gate
from starlette.requests import HTTPConnection

from backend.env import EnvSettings

from . import errors


@gate(denied=errors.FORBIDDEN_ORIGIN)
async def trusted_origin(
    connection: HTTPConnection, settings: Inject[EnvSettings]
) -> bool:
    is_browser = "origin" in connection.headers
    return not is_browser or connection.headers["origin"] == settings.frontend_base_url
