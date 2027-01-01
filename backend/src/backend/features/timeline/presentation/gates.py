from typing import Annotated

from fastapi import Response
from fastapi_canon import Bearer, Inject, authenticated, permission

from backend.features.timeline.application import Access
from backend.features.timeline.domain import Permission

from . import errors


@authenticated(denied=errors.UNAUTHENTICATED)
async def identify(
    access: Inject[Access], token: Annotated[str, Bearer()], response: Response
) -> Permission:
    response.headers["Cache-Control"] = "no-store"
    return access(token)


@permission(requires=identify, denied=errors.DENIED)
def allows(required: Permission, granted: Inject[Permission]) -> bool:
    return granted is required
