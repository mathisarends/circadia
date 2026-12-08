"""Play a trace through the real engine in a simulated world."""

import asyncio
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from circadia.adapters.encoding import encode
from circadia.adapters.journal import JsonLog
from circadia.adapters.room_api import RequestDecoder
from circadia.adapters.topics import MqttTopic
from circadia.adapters.zigbee import ZigbeeSensors
from circadia.application import Delivery, Engine
from circadia.config import Config
from circadia.domain import Event, ManualLightChangeEvent, TickEvent
from circadia.simulation import (
    NoPublisher,
    RecordingLights,
    TraceBroker,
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
    world = _TraceWorld(config, TraceBroker())
    with assemble(
        config=config, clock=clock, lights=lights, publisher=NoPublisher(), journal=log
    ) as container:
        engine = container.get(Engine)
        trace = await asyncio.to_thread(path.read_text, encoding="utf-8-sig")
        async with ZigbeeSensors(config, world.deliver, log, transport=world.broker):
            for location, frame in read_trace(path, trace):
                try:
                    while clock.seconds < frame.at:
                        await engine.broadcast(TickEvent())
                        clock.seconds += 1
                    if frame.lights is not None:
                        lights.available = frame.lights == "available"
                    for room, event in await world.play(frame):
                        await engine.handle(room, event)
                except ValueError as exc:
                    raise ValueError(f"{location}: {exc}") from exc
        await engine.broadcast(TickEvent())
    print(encode({"elapsed": clock.seconds, "commands": lights.commands}))


class _TraceWorld:
    """Turn trace frames into room events the way the live service would receive them."""

    def __init__(self, config: Config, broker: TraceBroker) -> None:
        self.broker = broker
        self._config = config
        self._requests = RequestDecoder(config)
        self._zigbee: list[Delivery] = []

    def deliver(self, room: str, event: Event) -> None:
        self._zigbee.append((room, event))

    async def play(self, frame: TraceFrame) -> list[Delivery]:
        if frame.topic is not None:
            data = json.dumps(frame.payload).encode()
            if frame.topic.startswith(MqttTopic.ROOM_PREFIX):
                return self._requests.decode(frame.topic, data, frame.retained)
            await self.broker.deliver(frame.topic, data, retain=frame.retained)
            events, self._zigbee = self._zigbee, []
            return events
        if frame.manual is not None:
            if frame.manual.room not in self._config.rooms:
                raise ValueError(f"Unknown room {frame.manual.room}")
            return [(frame.manual.room, ManualLightChangeEvent(frame.manual.on))]
        return []
