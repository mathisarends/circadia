from typing import Annotated

from fastapi import Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi_canon import Inject, authenticated, gate

from backend.features.timeline.application import Access
from backend.features.timeline.domain import Permission

from .errors import DENIED, UNAUTHENTICATED

_bearer = HTTPBearer(
    auto_error=False,
    description="Use a dedicated timeline token for the requested permission.",
)


@authenticated(denied=UNAUTHENTICATED)
async def identify(
    access: Inject[Access],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    response: Response,
) -> Permission:
    response.headers["Cache-Control"] = "no-store"
    return access(credentials.credentials if credentials else "")


@gate(requires=identify, denied=DENIED)
async def read_home(permission: Inject[Permission]) -> bool:
    return permission is Permission.READ


@gate(requires=identify, denied=DENIED)
async def control_rooms(permission: Inject[Permission]) -> bool:
    return permission is Permission.CONTROL


@gate(requires=identify, denied=DENIED)
async def read_people(permission: Inject[Permission]) -> bool:
    return permission is Permission.PEOPLE


@gate(requires=identify, denied=DENIED)
async def report_speakers(permission: Inject[Permission]) -> bool:
    return permission is Permission.OBSERVE
