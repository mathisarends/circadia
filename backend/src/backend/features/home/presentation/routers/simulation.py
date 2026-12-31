from fastapi import Response
from fastapi_canon import CanonResponse, Inject, Router

from backend.features.home.application import DayPreview, OutsideWorld
from backend.features.home.domain import LampId, RoomId, SensorId
from backend.features.home.presentation.errors import (
    DEVICE_NOT_FOUND_ERROR,
    HOME_REJECTED_ERROR,
)
from backend.features.home.presentation.schemas import (
    DayScenarioSchema,
    DayStepSchema,
    LampSwitchSchema,
)

router = Router(
    prefix="/simulation",
    namespace="simulation",
    tags=["simulation"],
    raises=[DEVICE_NOT_FOUND_ERROR],
)


@router.post(
    "/day",
    summary="Preview lighting and heating for one day without controlling devices",
    raises=[HOME_REJECTED_ERROR],
)
async def simulate_day(
    body: DayScenarioSchema, preview: Inject[DayPreview], response: Response
) -> list[DayStepSchema]:
    response.headers["Cache-Control"] = "no-store"
    steps = await preview.simulate(body.day, body.events)
    return [DayStepSchema.model_validate(step) for step in steps]


@router.put(
    "/lamps/{lamp_id}",
    summary="Switch a lamp as the Hue app would",
    response=CanonResponse.empty(),
)
async def switch_lamp(
    lamp_id: LampId, body: LampSwitchSchema, world: Inject[OutsideWorld]
) -> None:
    world.switch_lamp(lamp_id, is_on=body.is_on)


@router.post(
    "/sensors/{sensor_id}/motion",
    summary="Walk past a sensor",
    response=CanonResponse.empty(),
)
async def report_motion(sensor_id: SensorId, world: Inject[OutsideWorld]) -> None:
    world.report_motion(sensor_id)


@router.post(
    "/rooms/{room_id}/leave",
    summary="Empty a room at once",
    response=CanonResponse.empty(),
)
async def leave_room(room_id: RoomId, world: Inject[OutsideWorld]) -> None:
    world.leave(room_id)
