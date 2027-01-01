from fastapi_canon import Router

from backend.features.timeline.presentation import errors

from . import control, observe, people, read

router = Router(
    prefix="/timeline",
    tags=["timeline"],
    raises=[errors.UNAVAILABLE],
    include=[read.router, control.router, people.router, observe.router],
)
