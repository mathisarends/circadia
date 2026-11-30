"""Play a trace through the real engine in a simulated world."""

import asyncio
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from circadia.adapters.common import JsonLog, encode
from circadia.adapters.zigbee import Router
from circadia.application import Engine
from circadia.config import Config
from circadia.domain import TickEvent
from circadia.simulation.clock import VirtualClock
from circadia.simulation.lights import RecordingLights
from circadia.simulation.publisher import NoPublisher
from circadia.simulation.trace import read_trace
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
                if frame.topic:
                    events = router.decode(
                        frame.topic, json.dumps(frame.payload).encode(), frame.retained
                    )
                    for room, event in events:
                        await engine.handle(room, event)
            except ValueError as exc:
                raise ValueError(f"{location}: {exc}") from exc
        await engine.broadcast(TickEvent())
    print(encode({"elapsed": clock.seconds, "commands": lights.commands}))
