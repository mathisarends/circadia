from fastapi_canon import Feature

from .infrastructure.provider import TimelineProvider
from .presentation.routers import router

feature = Feature(name="timeline", routers=[router], providers=[TimelineProvider])
