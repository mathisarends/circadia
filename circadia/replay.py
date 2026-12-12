"""Play a trace through the real engine in a simulated world."""

import asyncio
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from z2mify import Decoder

from circadia.adapters.encoding import encode
from circadia.adapters.journal import JsonLog
from circadia.adapters.room_api import RequestDecoder
from circadia.adapters.topics import MqttTopic
from circadia.adapters.zigbee import ZigbeeSensors
from circadia.application import Delivery, Engine, Journal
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
    world = _TraceWorld(config, clock, log)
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
                for room, event in world.play(frame):
                    await engine.handle(room, event)
            except ValueError as exc:
                raise ValueError(f"{location}: {exc}") from exc
        await engine.broadcast(TickEvent())
    print(encode({"elapsed": clock.seconds, "commands": lights.commands}))


class _TraceWorld:
    """Turn trace frames into room events the way the live service would receive them.

    Zigbee2MQTT messages go through z2mify's decoder, stamped with the virtual time.
    """

    def __init__(self, config: Config, clock: VirtualClock, journal: Journal) -> None:
        self._config = config
        self._clock = clock
        self._requests = RequestDecoder(config)
        self._decoder = Decoder()
        self._zigbee: list[Delivery] = []
        self._sensors = ZigbeeSensors(config, self._collect, journal, self._decoder)

    def play(self, frame: TraceFrame) -> list[Delivery]:
        if frame.topic is not None:
            data = json.dumps(frame.payload).encode()
            if frame.topic.startswith(MqttTopic.ROOM_PREFIX):
                return self._requests.decode(frame.topic, data, frame.retained)
            at = self._clock.local()
            for event in self._decoder.feed(frame.topic, data, at=at, retained=frame.retained):
                self._sensors.handle(event)
            deliveries, self._zigbee = self._zigbee, []
            return deliveries
        if frame.manual is not None:
            if frame.manual.room not in self._config.rooms:
                raise ValueError(f"Unknown room {frame.manual.room}")
            return [(frame.manual.room, ManualLightChangeEvent(frame.manual.on))]
        return []

    def _collect(self, room: str, event: Event) -> None:
        self._zigbee.append((room, event))
