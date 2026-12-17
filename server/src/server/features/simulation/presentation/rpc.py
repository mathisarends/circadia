from datetime import date
from typing import Annotated

from fastapi_canon import Inject
from fastapi_canon.integrations.websockets import WebSocketChannel
from pydantic import Field

from server.features.simulation.application import SimulateHome
from server.features.simulation.presentation.schemas import RoomPreview, Simulation

_MINUTES_PER_DAY = 24 * 60

channel = WebSocketChannel(namespace="preview")


@channel.method(
    "simulate", summary="Simulate every room at one minute of a day, at one light level."
)
async def _simulate(
    minute: Annotated[int, Field(ge=0, lt=_MINUTES_PER_DAY)],
    lux: Annotated[float, Field(ge=0, allow_inf_nan=False)],
    occupied: bool,
    simulate: Inject[SimulateHome],
    day: Annotated[date | None, Field(description="Today when null.")] = None,
) -> Simulation:
    result = await simulate(day=day, minute=minute, lux=lux, occupied=occupied)
    return Simulation(
        day=result.local.date(),
        phase=result.phase,
        timezone=str(result.local.tzinfo),
        rooms=[RoomPreview.model_validate(room) for room in result.rooms],
    )
