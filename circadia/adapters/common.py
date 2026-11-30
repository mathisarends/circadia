import dataclasses
import json
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from circadia.domain import State


def encode(obj: object) -> str:
    def normalize(value: object) -> object:
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            return {field.name: getattr(value, field.name) for field in dataclasses.fields(value)}
        if isinstance(value, Mapping):
            return dict(value)
        if isinstance(value, frozenset):
            return sorted(value)
        raise TypeError(type(value).__name__)

    return json.dumps(obj, default=normalize, allow_nan=False, separators=(",", ":"))


class SystemClock:
    def __init__(self, zone: ZoneInfo) -> None:
        self.zone = zone

    def elapsed(self) -> float:
        return time.monotonic()

    def local(self) -> datetime:
        return datetime.now(self.zone)


class JsonLog:
    def record(self, kind: str, room: str, **fields: object) -> None:
        print(
            encode({"at": datetime.now(UTC).isoformat(), "kind": kind, "room": room, **fields}),
            flush=True,
        )


class NoPublisher:
    async def publish(self, room: str, state: State) -> None:
        """Replay already emits each state to the journal."""
