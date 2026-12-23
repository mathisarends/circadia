from fastapi_canon import CanonResponse, Inject, Router

from backend.features.home.application import HomeService

from .errors import HOME_NOT_FOUND_ERROR, INCONSISTENT_HOME_ERROR
from .mapper import to_home, to_home_schema
from .schema import HomeSchema

home_router = Router(prefix="/home", namespace="home", tags=["home"])


@home_router.get("", raises=[HOME_NOT_FOUND_ERROR])
async def get(service: Inject[HomeService]) -> HomeSchema:
    home = await service.get()
    return to_home_schema(home)


@home_router.put("", response=CanonResponse.empty(), raises=[INCONSISTENT_HOME_ERROR])
async def save(body: HomeSchema, service: Inject[HomeService]) -> None:
    home = to_home(body)
    await service.save(home)
