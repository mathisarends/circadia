from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo


class VirtualClock:
    """A clock that only moves when `seconds` is advanced, so nothing has to wait."""

    def __init__(self, start: datetime, zone: ZoneInfo) -> None:
        self.start = start.astimezone(UTC)
        self.zone = zone
        self.seconds = 0

    def local(self) -> datetime:
        return (self.start + timedelta(seconds=self.seconds)).astimezone(self.zone)

    def elapsed(self) -> float:
        return self.seconds
