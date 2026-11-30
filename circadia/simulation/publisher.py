from circadia.domain import State


class NoPublisher:
    async def publish(self, room: str, state: State) -> None:
        """Replay already emits each state to the journal."""
