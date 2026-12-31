from fastapi_canon import Feature

from .infrastructure.provider import TimelineProvider
from .presentation.routers import timeline

feature = Feature(
    name="timeline", routers=[timeline.router], providers=[TimelineProvider]
)
