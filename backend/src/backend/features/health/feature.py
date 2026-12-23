from fastapi_canon import Feature

from .infrastructure import HealthProvider
from .presentation import HEALTH_ERRORS

feature = Feature(name="health", providers=[HealthProvider], errors=HEALTH_ERRORS)
