from hueify.clip.models import DynamicsState

_MILLISECONDS_PER_SECOND = 1000


def fade_over(seconds: float) -> DynamicsState:
    return DynamicsState(duration=round(seconds * _MILLISECONDS_PER_SECOND))
