from fastapi import status
from fastapi_canon import Error

from backend.features.home.domain import HomeNotFoundError, InconsistentHomeError

HOME_NOT_FOUND_ERROR = Error(
    error=HomeNotFoundError,
    status=status.HTTP_404_NOT_FOUND,
    code="home_not_found",
    detail="No home has been saved yet.",
)

INCONSISTENT_HOME_ERROR = Error(
    error=InconsistentHomeError,
    status=status.HTTP_422_UNPROCESSABLE_CONTENT,
    code="inconsistent_home",
    detail="Ids must be unique and the occupied room must exist.",
)
