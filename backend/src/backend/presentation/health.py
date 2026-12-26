from fastapi_canon import Router

from .schema import HealthResponse

router = Router(namespace="health", tags=["health"])


@router.get("/health", summary="Tell whether the API is up")
async def get() -> HealthResponse:
    return HealthResponse()
