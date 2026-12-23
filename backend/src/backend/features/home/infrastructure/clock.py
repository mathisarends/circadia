from datetime import datetime
from time import monotonic

from backend.features.home.application import HomeClock


class LocalClock(HomeClock):
    def minute(self) -> float:
        now = datetime.now().astimezone()
        return now.hour * 60 + now.minute + now.second / 60

    def elapsed_seconds(self) -> float:
        return monotonic()
