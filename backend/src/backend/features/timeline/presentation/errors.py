from fastapi import status
from fastapi_canon import Error
from fastapi_canon.error import InvalidArgument, Unavailable

from backend.features.timeline.domain import (
    AccessDeniedError,
    AuthenticationError,
    InvalidIntentError,
    InvalidReportError,
    UnavailableError,
)

UNAUTHENTICATED = Error(
    error=AuthenticationError,
    status=status.HTTP_401_UNAUTHORIZED,
    code="timeline_unauthenticated",
    detail="A valid timeline bearer token is required.",
    headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
    openapi_headers={"WWW-Authenticate": {"schema": {"type": "string"}}},
)
DENIED = Error(
    error=AccessDeniedError,
    status=status.HTTP_403_FORBIDDEN,
    code="timeline_forbidden",
    detail="This token does not grant the required timeline permission.",
    headers={"Cache-Control": "no-store"},
)
UNAVAILABLE = Unavailable(
    UnavailableError,
    code="timeline_unavailable",
    detail="The requested home service is unavailable.",
)
REPORT_REJECTED = InvalidArgument(
    InvalidReportError,
    code="observation_rejected",
    detail="Check the configured source, person, room and timestamp.",
)
INVALID = InvalidArgument(
    InvalidIntentError,
    code="intent_rejected",
    detail="Check the configured room, action and arguments.",
)
