from fastapi_canon import Inject, Router

from backend.features.home.application import LiveHome

from .mapper import to_home_schema
from .schema import HomeSchema

home_router = Router(prefix="/home", namespace="home", tags=["home"])


@home_router.get("")
async def get(live: Inject[LiveHome]) -> HomeSchema:
    return to_home_schema(live.home)
