from datetime import UTC

from circadia.adapters.encoding import encode
from circadia.application import Clock


class JsonLog:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def record(self, kind: str, room: str, **fields: object) -> None:
        at = self._clock.local().astimezone(UTC).isoformat()
        print(encode({"at": at, "kind": kind, "room": room, **fields}), flush=True)
