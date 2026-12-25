from collections.abc import Iterator
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator


class _ManualChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room: str
    on: bool | None = None
    light: str | None = None
    properties: frozenset[str] = frozenset()


class _Connectivity(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    room: str
    light: str
    online: bool


class _Outdoor(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    temperature: float = Field(ge=-90, le=65)
    humidity: float = Field(ge=0, le=100)


class TraceFrame(BaseModel):
    """A moment in the trace, with at most one thing that happens at it."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    at: int = Field(ge=0, strict=True)
    topic: str | None = None
    payload: JsonValue = None
    retained: bool = False
    manual: _ManualChange | None = None
    outdoor: _Outdoor | None = None
    connectivity: _Connectivity | None = None
    lights: Literal["available", "unavailable"] | None = None

    @model_validator(mode="after")
    def check_content(self) -> Self:
        if (self.topic is None) != (self.payload is None):
            raise ValueError("Supply both topic and payload for a message")
        contents = (
            self.topic,
            self.manual,
            self.connectivity,
            self.lights,
            self.outdoor,
        )
        if sum(content is not None for content in contents) > 1:
            raise ValueError(
                "Supply only one of message, manual, connectivity, lights or outdoor"
            )
        return self


def read_trace(path: Path, text: str) -> Iterator[tuple[str, TraceFrame]]:
    previous_at = 0
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        location = f"{path}:{lineno}"
        try:
            frame = TraceFrame.model_validate_json(line)
            if frame.at < previous_at:
                raise ValueError("Frames must be ordered by elapsed seconds")
        except ValueError as exc:
            raise ValueError(f"{location}: {exc}") from exc
        previous_at = frame.at
        yield location, frame
