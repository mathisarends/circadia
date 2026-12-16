"""The failures a screen can act on, declared once for every operation that may raise them."""

from fastapi_canon import Error

from server.application.home_control import (
    ModeNotFound,
    RequestNotDelivered,
    RoomNotFound,
    SceneNotFound,
)
from server.domain.floorplan import FloorplanRejected
from server.presentation.contracts import Rejection


def _rejection(error: FloorplanRejected) -> Rejection:
    # The domain words its rejections for people, so they may reach the screen.
    return Rejection(reason=str(error))


FLOORPLAN_REJECTED = Error(
    FloorplanRejected,
    status=422,
    code="floorplan_rejected",
    title="The floor plan does not fit the home",
    extensions=_rejection,
)
ROOM_NOT_FOUND = Error(RoomNotFound, status=404, code="room_not_found", title="No such room")
SCENE_NOT_FOUND = Error(
    SceneNotFound, status=404, code="scene_not_found", title="The room has no such scene"
)
MODE_NOT_FOUND = Error(
    ModeNotFound, status=404, code="mode_not_found", title="The room has no such mode"
)
REQUEST_NOT_DELIVERED = Error(
    RequestNotDelivered,
    status=503,
    code="request_not_delivered",
    title="The engine cannot be reached",
    detail="Circadia is not connected to the MQTT broker. Try again in a moment.",
)
