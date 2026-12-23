from fastapi_canon import Feature

from backend.features.health.infrastructure import HealthProvider
from backend.features.health.presentation import HEALTH_ERRORS

feature = Feature(name="health", providers=[HealthProvider], errors=HEALTH_ERRORS)
