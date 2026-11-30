import time
from datetime import datetime
from zoneinfo import ZoneInfo


class SystemClock:
    def __init__(self, zone: ZoneInfo) -> None:
        self.zone = zone

    def elapsed(self) -> float:
        return time.monotonic()

    def local(self) -> datetime:
        return datetime.now(self.zone)
