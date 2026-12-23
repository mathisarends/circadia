from fastapi_canon import CanonResponse, Inject, Router

from backend.features.home.application import HomeService
from backend.features.home.presentation.errors import HOME_NOT_FOUND_ERROR, INCONSISTENT_HOME_ERROR
from backend.features.home.presentation.mapper import to_home, to_home_schema
from backend.features.home.presentation.schema import HomeSchema

home_router = Router(prefix="/home", namespace="home", tags=["home"])


@home_router.get("", raises=[HOME_NOT_FOUND_ERROR])
async def get(service: Inject[HomeService]) -> HomeSchema:
    home = await service.get()
    return to_home_schema(home)


@home_router.put("", response=CanonResponse.empty(), raises=[INCONSISTENT_HOME_ERROR])
async def save(body: HomeSchema, service: Inject[HomeService]) -> None:
    home = to_home(body)
    await service.save(home)
