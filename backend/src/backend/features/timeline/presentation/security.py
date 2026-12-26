from typing import Annotated

from fastapi import Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.features.timeline.application import Access
from backend.features.timeline.domain import Permission

_bearer = HTTPBearer(auto_error=False)
type Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def authorize(
    access: Access,
    credentials: HTTPAuthorizationCredentials | None,
    response: Response,
    *,
    scope: Permission = Permission.READ,
) -> None:
    response.headers["Cache-Control"] = "no-store"
    access(credentials.credentials if credentials else "", scope)
