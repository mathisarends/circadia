from fastapi_canon import Feature

from .infrastructure.di import TimelineProvider
from .presentation import timeline

feature = Feature(
    name="timeline", routers=[timeline.router], providers=[TimelineProvider]
)
