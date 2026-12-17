"""Arrange the floor plan. Every screen sees each saved change in the feed."""

from fastapi_canon import Inject
from fastapi_canon.integrations.websockets import WebSocketChannel

from server.application.home_control import FloorplanEditor
from server.presentation import contracts, mapping
from server.presentation.errors import FLOORPLAN_REJECTED

channel = WebSocketChannel(namespace="floorplan")


@channel.method(
    "put_room",
    raises=[FLOORPLAN_REJECTED],
    summary="Add a room or replace the one with its id. The last change of a room wins.",
)
async def _put_room(
    room: contracts.FloorplanRoom, editor: Inject[FloorplanEditor]
) -> contracts.FloorplanRoom:
    return mapping.floorplan_room(await editor.put_room(mapping.room_of(room)))


@channel.method("remove_room", summary="Remove a room. An unknown room changes nothing.")
async def _remove_room(room: str, editor: Inject[FloorplanEditor]) -> None:
    await editor.remove_room(room)


@channel.method(
    "replace",
    raises=[FLOORPLAN_REJECTED],
    summary="Start over with these rooms, for instance from a new suggestion.",
)
async def _replace(
    rooms: list[contracts.FloorplanRoom], editor: Inject[FloorplanEditor]
) -> list[contracts.FloorplanRoom]:
    plan = await editor.replace(mapping.room_of(room) for room in rooms)
    return [mapping.floorplan_room(room) for room in plan.rooms]
