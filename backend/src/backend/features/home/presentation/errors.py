from fastapi import status
from fastapi_canon import Error

from backend.features.home.domain import (
    DeviceNotFoundError,
    HomeRejectedError,
    PreviewNotHeldError,
)

from .schema import RejectionSchema


def _rejection(error: HomeRejectedError) -> RejectionSchema:
    return RejectionSchema(reason=error.reason)


HOME_REJECTED_ERROR = Error(
    error=HomeRejectedError,
    status=status.HTTP_422_UNPROCESSABLE_CONTENT,
    code="home_rejected",
    detail="The home does not allow this change.",
    extensions=_rejection,
)

DEVICE_NOT_FOUND_ERROR = Error(
    error=DeviceNotFoundError,
    status=status.HTTP_404_NOT_FOUND,
    code="device_not_found",
    detail="There is no such room, lamp or sensor in the home.",
)

PREVIEW_NOT_HELD_ERROR = Error(
    error=PreviewNotHeldError,
    status=status.HTTP_409_CONFLICT,
    code="preview_not_held",
    detail="Open preview.hold for the room first.",
)


class ForbiddenOriginError(Exception):
    pass


FORBIDDEN_ORIGIN_ERROR = Error(
    error=ForbiddenOriginError,
    status=status.HTTP_403_FORBIDDEN,
    code="forbidden_origin",
    detail="Only the Circadia frontend may connect from a browser.",
)
