from fastapi_canon.error import Conflict, Forbidden, InvalidArgument, NotFound

from backend.features.home.application import ForbiddenOriginError
from backend.features.home.domain import (
    DeviceNotFoundError,
    HomeRejectedError,
    PreviewNotHeldError,
)

from .schemas import RejectionSchema


def _rejection(error: HomeRejectedError) -> RejectionSchema:
    return RejectionSchema(reason=error.reason)


HOME_REJECTED = InvalidArgument(
    HomeRejectedError,
    detail="The home does not allow this change.",
    extensions=_rejection,
)

DEVICE_NOT_FOUND = NotFound(
    DeviceNotFoundError,
    detail="There is no such room, lamp or sensor in the home.",
)

PREVIEW_NOT_HELD = Conflict(
    PreviewNotHeldError, detail="Open preview.hold for the room first."
)

FORBIDDEN_ORIGIN = Forbidden(
    ForbiddenOriginError,
    detail="Only the Circadia frontend may connect from a browser.",
)
