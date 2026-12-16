from typing import Annotated

from fastapi import Query, Response
from fastapi_canon import APIRouter, Inject

from server.features.simulation.application import SimulateHome
from server.features.simulation.presentation.schemas import Scenario, SimulationResponse

router = APIRouter(tags=["simulation"])


@router.head("/simulation", include_in_schema=False)
@router.get("/simulation", response_model=SimulationResponse, operation_id="simulate_home")
async def simulation(
    scenario: Annotated[Scenario, Query()],
    simulate: Inject[SimulateHome],
    response: Response,
) -> SimulationResponse:
    result = await simulate(
        day=scenario.day, minute=scenario.minute, lux=scenario.lux, occupied=scenario.occupied
    )
    response.headers["Cache-Control"] = "no-store"
    return SimulationResponse(
        day=result.local.date(),
        phase=result.phase,
        timezone=str(result.local.tzinfo),
        rooms=result.rooms,
    )
