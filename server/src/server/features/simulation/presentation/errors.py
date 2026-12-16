from fastapi import Request
from fastapi.responses import PlainTextResponse


async def invalid_scenario(_request: Request, _error: Exception) -> PlainTextResponse:
    return PlainTextResponse("Invalid simulation parameters", status_code=400)
