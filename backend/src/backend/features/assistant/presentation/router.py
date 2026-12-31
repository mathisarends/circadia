from fastapi_canon import Inject, Router
from mcp.types import ToolAnnotations

from backend.features.assistant.application import Rooms
from backend.features.assistant.domain import Device, Receipt, Room, TemperatureReport
from circadia.config import Temperature

from .errors import INVALID_REQUEST, NO_HEATING, UNAVAILABLE, UNKNOWN_ROOM
from .gates import control_heating

router = Router()
_READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
_CHANGE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, open_world_hint=False
)


@router.mcp.tool(
    description="List configured rooms with IDs, names and temperature capabilities.",
    raises=[UNAVAILABLE],
    annotations=_READ,
)
async def list_rooms(rooms: Inject[Rooms]) -> list[Room]:
    return rooms.catalog()


@router.mcp.tool(
    description="List lamps, sensors and thermostats, optionally by room ID.",
    raises=[UNAVAILABLE, UNKNOWN_ROOM],
    annotations=_READ,
)
async def list_devices(rooms: Inject[Rooms], room: str | None = None) -> list[Device]:
    return rooms.devices(room)


@router.mcp.tool(
    description=(
        "Read measured and target temperatures in °C by room ID. "
        "A null temperature means no fresh reading. Control false means simulation."
    ),
    raises=[UNAVAILABLE, UNKNOWN_ROOM],
    annotations=_READ,
)
async def get_temperature(room: str, rooms: Inject[Rooms]) -> TemperatureReport:
    return await rooms.temperature(room)


@router.mcp.tool(
    description=(
        "Request an absolute target of 5 to 30 °C in 0.5 °C steps for a positive "
        "duration up to 24h (e.g. 45m). Published confirms sending only. "
        "Control false means simulation. Check get_temperature before retrying."
    ),
    requires=control_heating,
    raises=[UNAVAILABLE, UNKNOWN_ROOM, NO_HEATING, INVALID_REQUEST],
    annotations=_CHANGE,
)
async def set_temperature(
    room: str, temperature: Temperature, duration: str, *, rooms: Inject[Rooms]
) -> Receipt:
    return await rooms.change(room, temperature=temperature, duration=duration)


@router.mcp.tool(
    description=(
        "Release a temporary remote temperature request by room ID. "
        "Keeps physical thermostat choices. Published confirms sending only. "
        "Control false means simulation."
    ),
    requires=control_heating,
    raises=[UNAVAILABLE, UNKNOWN_ROOM, NO_HEATING, INVALID_REQUEST],
    annotations=_CHANGE,
)
async def reset_temperature(room: str, rooms: Inject[Rooms]) -> Receipt:
    return await rooms.change(room, temperature=None, duration=None)
