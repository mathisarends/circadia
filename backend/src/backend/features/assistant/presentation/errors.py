from fastapi_canon.error import Forbidden, InvalidArgument, NotFound, Unavailable

from backend.features.assistant.domain import (
    HeatingUnavailableError,
    InvalidHeatingRequestError,
    ReadOnlyError,
    UnavailableError,
    UnknownRoomError,
)

READ_ONLY = Forbidden(
    ReadOnlyError, code="heating_forbidden", detail="A control token is required."
)
UNKNOWN_ROOM = NotFound(
    UnknownRoomError,
    code="unknown_room",
    detail="Use a room ID returned by list_rooms.",
)
NO_HEATING = InvalidArgument(
    HeatingUnavailableError,
    code="no_heating",
    detail="This room has no heating plan.",
)
INVALID_REQUEST = InvalidArgument(
    InvalidHeatingRequestError,
    code="invalid_heating_request",
    detail="Use 5 to 30 °C in half degrees and a duration up to 24h, e.g. 45m.",
)
UNAVAILABLE = Unavailable(
    UnavailableError,
    code="engine_unavailable",
    detail="Check the engine configuration, online status and broker access.",
)
