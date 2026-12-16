from datetime import UTC

from circadia.adapters.encoding import encode
from circadia.application import Clock, Journal


class JsonLog:
    def __init__(self, clock: Clock, history: Journal | None = None) -> None:
        self._clock = clock
        self._history = history

    def record(self, kind: str, room: str, **fields: object) -> None:
        if self._history is not None:
            self._history.record(kind, room, **fields)
        at = self._clock.local().astimezone(UTC).isoformat()
        print(encode({"at": at, "kind": kind, "room": room, **fields}), flush=True)
