"""Play a trace through the real engine in a simulated world."""

import asyncio
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from circadia.adapters.encoding import encode
from circadia.adapters.journal import JsonLog
from circadia.adapters.router import Router
from circadia.application import Engine
from circadia.config import Config
from circadia.domain import Event, ManualLightChangeEvent, TickEvent
from circadia.simulation import (
    NoPublisher,
    RecordingLights,
    TraceFrame,
    VirtualClock,
    read_trace,
)
from circadia.wiring import assemble


async def replay(config: Config, path: Path, start: datetime) -> None:
    if start.tzinfo is None:
        raise ValueError("Replay start needs a UTC offset")
    clock = VirtualClock(start, ZoneInfo(config.timezone))
    log = JsonLog(clock)
    lights = RecordingLights()
    router = Router(config)
    with assemble(
        config=config, clock=clock, lights=lights, publisher=NoPublisher(), journal=log
    ) as container:
        engine = container.get(Engine)
        trace = await asyncio.to_thread(path.read_text, encoding="utf-8-sig")
        for location, frame in read_trace(path, trace):
            try:
                while clock.seconds < frame.at:
                    await engine.broadcast(TickEvent())
                    clock.seconds += 1
                if frame.lights is not None:
                    lights.available = frame.lights == "available"
                for room, event in _events(frame, router, config):
                    await engine.handle(room, event)
            except ValueError as exc:
                raise ValueError(f"{location}: {exc}") from exc
        await engine.broadcast(TickEvent())
    print(encode({"elapsed": clock.seconds, "commands": lights.commands}))


def _events(frame: TraceFrame, router: Router, config: Config) -> list[tuple[str, Event]]:
    if frame.topic:
        return router.decode(frame.topic, json.dumps(frame.payload).encode(), frame.retained)
    if frame.manual is not None:
        if frame.manual.room not in config.rooms:
            raise ValueError(f"Unknown room {frame.manual.room}")
        return [(frame.manual.room, ManualLightChangeEvent(frame.manual.on))]
    return []
