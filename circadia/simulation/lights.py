from circadia.domain import LightCommand


class RecordingLights:
    """Keep every command for a summary. Meant for finite runs, as the list only grows."""

    def __init__(self) -> None:
        self.commands: list[tuple[str, LightCommand]] = []

    async def apply(self, room: str, command: LightCommand) -> None:
        self.commands.append((room, command))


class DryRunLights:
    """Discard every command, which makes it safe for the long-running service."""

    async def apply(self, room: str, command: LightCommand) -> None:
        """The application journal records the simulated command."""
