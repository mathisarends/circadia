import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Self
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator

from circadia.adapters.common import JsonLog, NoPublisher, encode
from circadia.adapters.zigbee import Router
from circadia.application import Engine
from circadia.config import Config
from circadia.domain import Command, Tick
from circadia.wiring import assemble


class VirtualClock:
    def __init__(self, start: datetime, zone: ZoneInfo) -> None:
        self.start = start.astimezone(UTC)
        self.zone = zone
        self.seconds = 0

    def local(self) -> datetime:
        return (self.start + timedelta(seconds=self.seconds)).astimezone(self.zone)

    def elapsed(self) -> float:
        return self.seconds


class SimulatedLights:
    def __init__(self) -> None:
        self.commands: list[tuple[str, Command]] = []

    async def apply(self, room: str, command: Command) -> None:
        self.commands.append((room, command))


class Frame(BaseModel):
    model_config = ConfigDict(extra="forbid")
    at: int = Field(ge=0, strict=True)
    topic: str | None = None
    payload: object = None
    retained: bool = False

    @model_validator(mode="after")
    def check_message(self) -> Self:
        if (self.topic is None) != (self.payload is None):
            raise ValueError("Supply both topic and payload for a message")
        return self


async def replay(config: Config, path: Path, start: datetime) -> None:
    if start.tzinfo is None:
        raise ValueError("Replay start needs a UTC offset")
    clock = VirtualClock(start, ZoneInfo(config.timezone))
    log = JsonLog()
    lights = SimulatedLights()
    router = Router(config)
    with assemble(config, clock, lights, NoPublisher(), log) as container:
        engine = container.get(Engine)
        trace = await asyncio.to_thread(path.read_text, encoding="utf-8-sig")
        for lineno, line in enumerate(trace.splitlines(), 1):
            if not line.strip():
                continue
            try:
                frame = Frame.model_validate_json(line)
                if frame.at < clock.seconds:
                    raise ValueError("Frames must be ordered by elapsed seconds")
                while clock.seconds < frame.at:
                    for room in engine.states:
                        await engine.handle(room, Tick())
                    clock.seconds += 1
                if frame.topic:
                    events = router.decode(
                        frame.topic, json.dumps(frame.payload).encode(), frame.retained
                    )
                    for room, event in events:
                        await engine.handle(room, event)
            except ValueError as exc:
                raise ValueError(f"{path}:{lineno}: {exc}") from exc
        for room in engine.states:
            await engine.handle(room, Tick())
    print(encode({"elapsed": clock.seconds, "commands": lights.commands}))
