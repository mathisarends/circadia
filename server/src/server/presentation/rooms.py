"""Ask the engine to change the light of a room.

A call returns once the engine has the request. What it does shows up in the feed,
as lamp changes and a new room status.
"""

from typing import Annotated

from fastapi_canon import Inject
from fastapi_canon.integrations.websockets import WebSocketChannel
from pydantic import Field

from circadia.application import correlated
from server.application.home_control import RoomControl
from server.presentation.errors import (
    MODE_NOT_FOUND,
    REQUEST_NOT_DELIVERED,
    ROOM_NOT_FOUND,
    SCENE_NOT_FOUND,
)

type _Correlation = Annotated[str | None, Field(min_length=1, max_length=128)]

# Every request can name an unknown room or find the engine unreachable.
channel = WebSocketChannel(namespace="rooms", raises=[ROOM_NOT_FOUND, REQUEST_NOT_DELIVERED])


@channel.method(
    "apply_scene",
    raises=[SCENE_NOT_FOUND],
    summary="Apply a scene now as a manual choice, even in daylight.",
)
async def _apply_scene(
    room: str, scene: str, control: Inject[RoomControl], correlation_id: _Correlation = None
) -> None:
    with correlated(correlation_id):
        await control.apply_scene(room, scene)


@channel.method("turn_off", summary="Switch the room off and keep it off for the visit.")
async def _turn_off(
    room: str, control: Inject[RoomControl], correlation_id: _Correlation = None
) -> None:
    with correlated(correlation_id):
        await control.turn_off(room)


@channel.method("pause", summary="Keep the current scene for the room's pause_for.")
async def _pause(
    room: str, control: Inject[RoomControl], correlation_id: _Correlation = None
) -> None:
    with correlated(correlation_id):
        await control.pause(room)


@channel.method("resume", summary="Resume automatic scene changes early.")
async def _resume(
    room: str, control: Inject[RoomControl], correlation_id: _Correlation = None
) -> None:
    with correlated(correlation_id):
        await control.resume(room)


@channel.method(
    "set_mode",
    raises=[MODE_NOT_FOUND],
    summary="Select a configured mode, or return to the schedule with null.",
)
async def _set_mode(
    room: str, mode: str | None, control: Inject[RoomControl], correlation_id: _Correlation = None
) -> None:
    with correlated(correlation_id):
        await control.set_mode(room, mode)
