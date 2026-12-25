import asyncio
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from z2mify import Decoder

from circadia.adapters.encoding import encode
from circadia.adapters.journal import JsonLog
from circadia.adapters.offline import NoPublisher, RecordingLights, VirtualClock
from circadia.adapters.room_api import RequestDecoder
from circadia.adapters.topics import MqttTopic
from circadia.adapters.zigbee import ZigbeeSensors, muted_z2mify_logs
from circadia.application import Delivery, Engine, Journal
from circadia.config import Config
from circadia.domain import (
    AirReportEvent,
    Event,
    LightAvailabilityEvent,
    ManualLightChangeEvent,
    TickEvent,
)
from circadia.traces.frames import TraceFrame, read_trace
from circadia.wiring import assemble


async def replay(config: Config, path: Path, start: datetime) -> None:
    if start.tzinfo is None:
        raise ValueError("Replay start needs a UTC offset")
    clock = VirtualClock(start, ZoneInfo(config.timezone))
    log = JsonLog(clock)
    lights = RecordingLights()
    world = _TraceWorld(config, clock, log)
    with (
        assemble(
            config=config,
            clock=clock,
            lights=lights,
            publisher=NoPublisher(),
            journal=log,
        ) as container,
        muted_z2mify_logs(),
    ):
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
                    if isinstance(event, LightAvailabilityEvent):
                        missing = engine.states[room].context.unreachable_lights
                        if len(missing) == len(config.lights_for(room)):
                            lights.unavailable_rooms.add(room)
                        else:
                            lights.unavailable_rooms.discard(room)
            except ValueError as exc:
                raise ValueError(f"{location}: {exc}") from exc
        await engine.broadcast(TickEvent())
    print(encode({"elapsed": clock.seconds, "commands": lights.commands}))


class _TraceWorld:
    def __init__(self, config: Config, clock: VirtualClock, journal: Journal) -> None:
        self._config = config
        self._clock = clock
        self._requests = RequestDecoder(config)
        self._decoder = Decoder()
        self._zigbee: list[Delivery] = []
        self._sensors = ZigbeeSensors(config, self._collect, journal, self._decoder)

    def play(self, frame: TraceFrame) -> list[Delivery]:
        if frame.outdoor:
            weather = AirReportEvent(
                None,
                temperature=frame.outdoor.temperature,
                humidity=frame.outdoor.humidity,
            )
            return [(room, weather) for room in self._config.rooms]
        if frame.topic is not None:
            data = json.dumps(frame.payload).encode()
            if frame.topic.startswith(MqttTopic.ROOM_PREFIX):
                return self._requests.decode(frame.topic, data, retained=frame.retained)
            at = self._clock.local()
            for event in self._decoder.feed(
                frame.topic, data, at=at, retained=frame.retained
            ):
                self._sensors.handle(event)
            deliveries, self._zigbee = self._zigbee, []
            return deliveries
        if frame.manual is not None:
            manual = frame.manual
            light = (
                None if manual.light is None else self._light(manual.room, manual.light)
            )
            if manual.room not in self._config.rooms:
                raise ValueError(f"Unknown room {manual.room}")
            return [
                (
                    manual.room,
                    ManualLightChangeEvent(
                        on=manual.on, light=light, properties=manual.properties
                    ),
                )
            ]
        if link := frame.connectivity:
            light = self._light(link.room, link.light)
            return [(link.room, LightAvailabilityEvent(light, online=link.online))]
        return []

    def _light(self, room: str, name: str) -> str:
        if room not in self._config.rooms:
            raise ValueError(f"Unknown room {room}")
        lamp = self._config.rooms[room].settings.lamps.get(name)
        if lamp is None:
            raise ValueError(f"Unknown light {name} in {room}")
        return str(lamp.hue)

    def _collect(self, room: str, event: Event) -> None:
        self._zigbee.append((room, event))
