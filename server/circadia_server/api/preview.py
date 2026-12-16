"""Try out how the home would respond, without touching a lamp.

Each screen asks for its own moment, so previews are not shared in the feed.
"""

from datetime import date, datetime, time
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi_canon import Inject
from fastapi_canon.integrations.websockets import RpcChannel
from pydantic import Field

from circadia.config import Config
from circadia.replay import simulate_home
from circadia_server.api.contracts import RoomPreview, Simulation

_MINUTES_PER_DAY = 24 * 60

channel = RpcChannel(namespace="preview")


@channel.method(
    "simulate", summary="Simulate every room at one minute of a day, at one light level."
)
async def _simulate(
    minute: Annotated[int, Field(ge=0, lt=_MINUTES_PER_DAY)],
    lux: Annotated[float, Field(ge=0, allow_inf_nan=False)],
    occupied: bool,
    config: Inject[Config],
    day: Annotated[date | None, Field(description="Today when null.")] = None,
) -> Simulation:
    zone = ZoneInfo(config.timezone)
    day = day if day is not None else datetime.now(zone).date()
    at = time(*divmod(minute, 60))
    rooms = await simulate_home(config, day, at, lux, occupied=occupied)
    return Simulation(
        day=day,
        phase=config.phase_clock()(datetime.combine(day, at, tzinfo=zone)),
        timezone=config.timezone,
        rooms=[RoomPreview.model_validate(room) for room in rooms],
    )
