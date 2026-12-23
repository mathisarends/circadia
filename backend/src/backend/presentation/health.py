from typing import Literal

from fastapi import APIRouter, status

from .schema import Schema

router = APIRouter(tags=["health"])


class HealthResponse(Schema):
    status: Literal["ok"] = "ok"


@router.get(
    "/health",
    operation_id="health.get",
    status_code=status.HTTP_200_OK,
    response_model=HealthResponse,
)
async def get_health() -> HealthResponse:
    return HealthResponse()
