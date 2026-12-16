from circadia.application import LightUnavailable
from circadia.domain import LightCommand


class RecordingLights:
    """Keep every confirmed command. Meant for finite runs, as the list only grows."""

    def __init__(self) -> None:
        self.commands: list[tuple[str, LightCommand]] = []
        self.available = True
        self.unavailable_rooms: set[str] = set()

    async def apply(self, room: str, command: LightCommand) -> None:
        if not self.available or room in self.unavailable_rooms:
            raise LightUnavailable("Simulated lights are unavailable")
        self.commands.append((room, command))


class DryRunLights:
    """Discard every command, which makes it safe for the long-running service."""

    async def apply(self, room: str, command: LightCommand) -> None:
        """The application journal records the simulated command."""

    def rebind(self, _config: object) -> None:
        """Every lamp accepts the simulated commands."""

    async def follow(self, _report: object) -> None:
        """Simulated lights never change by themselves, so there is nothing to report."""
