from fastapi import status
from fastapi_canon import Error

from backend.features.timeline.domain import (
    AccessDeniedError,
    InvalidIntentError,
    UnavailableError,
)

DENIED = Error(
    error=AccessDeniedError,
    status=status.HTTP_403_FORBIDDEN,
    code="timeline_forbidden",
    detail="A bearer token with the required permission is missing.",
)
UNAVAILABLE = Error(
    error=UnavailableError,
    status=status.HTTP_503_SERVICE_UNAVAILABLE,
    code="timeline_unavailable",
    detail="The requested home service is unavailable.",
)
INVALID = Error(
    error=InvalidIntentError,
    status=status.HTTP_422_UNPROCESSABLE_CONTENT,
    code="intent_rejected",
    detail="Check the configured room, action and arguments.",
)
