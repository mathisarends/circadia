from fastapi_canon import Router

from backend.features.timeline.presentation.errors import UNAVAILABLE

from . import control, observe, people, read

router = Router(
    prefix="/timeline",
    tags=["timeline"],
    raises=[UNAVAILABLE],
    include=[read.router, control.router, people.router, observe.router],
)
