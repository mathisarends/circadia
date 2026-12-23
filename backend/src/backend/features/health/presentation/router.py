from fastapi_canon import Inject, Router

from backend.features.health.application import ReadinessCheck
from backend.features.health.presentation.errors import SERVICE_NOT_READY_ERROR
from backend.features.health.presentation.schema import HealthResponse, ReadinessResponse

health_router = Router(namespace="system", tags=["system"])


@health_router.get("/health")
async def health_check() -> HealthResponse:
    return HealthResponse()


@health_router.get("/readiness", raises=[SERVICE_NOT_READY_ERROR])
async def readiness_check(readiness: Inject[ReadinessCheck]) -> ReadinessResponse:
    await readiness.check()
    return ReadinessResponse()
