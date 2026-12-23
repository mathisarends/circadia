from fastapi_canon import CanonResponse, Inject, Router

from backend.features.home.application import OutsideWorld

from .errors import DEVICE_NOT_FOUND_ERROR
from .schema import LampSwitchSchema

simulation_router = Router(
    prefix="/simulation",
    namespace="simulation",
    tags=["simulation"],
    raises=[DEVICE_NOT_FOUND_ERROR],
)


@simulation_router.put(
    "/lamps/{lamp_id}", summary="Switch a lamp as the Hue app would", response=CanonResponse.empty()
)
async def switch_lamp(lamp_id: str, body: LampSwitchSchema, world: Inject[OutsideWorld]) -> None:
    world.switch_lamp(lamp_id, is_on=body.is_on)


@simulation_router.post(
    "/sensors/{sensor_id}/motion", summary="Walk past a sensor", response=CanonResponse.empty()
)
async def report_motion(sensor_id: str, world: Inject[OutsideWorld]) -> None:
    world.report_motion(sensor_id)


@simulation_router.post(
    "/rooms/{room_id}/leave", summary="Empty a room at once", response=CanonResponse.empty()
)
async def leave_room(room_id: str, world: Inject[OutsideWorld]) -> None:
    world.leave(room_id)
