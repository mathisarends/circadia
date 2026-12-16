from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from circadia.application import LightUnavailable
from circadia.domain import LightCommand, State


class VirtualClock:
    def __init__(self, start: datetime, zone: ZoneInfo) -> None:
        self.start = start.astimezone(UTC)
        self.zone = zone
        self.seconds = 0

    def local(self) -> datetime:
        return (self.start + timedelta(seconds=self.seconds)).astimezone(self.zone)

    def elapsed(self) -> float:
        return self.seconds


class RecordingLights:
    """Only for finite visits and traces. The command history grows with every write."""

    def __init__(self) -> None:
        self.commands: list[tuple[str, LightCommand]] = []
        self.available = True
        self.unavailable_rooms: set[str] = set()

    async def apply(self, room: str, command: LightCommand) -> None:
        if not self.available or room in self.unavailable_rooms:
            raise LightUnavailable("Simulated lights are unavailable")
        self.commands.append((room, command))


class DryRunLights:
    """The live service journals commands without transmitting or retaining them."""

    async def apply(self, room: str, command: LightCommand) -> None:
        pass

    def rebind(self, _config: object) -> None:
        pass

    async def follow(self, _report: object) -> None:
        pass


class NoPublisher:
    async def publish(self, room: str, state: State) -> None:
        pass
