"""Play a trace through the real engine in a simulated world."""

import asyncio
import json
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from typing import TypedDict
from zoneinfo import ZoneInfo

from z2mify import Decoder

from circadia.adapters.encoding import CommandPayload, command_payload, encode
from circadia.adapters.journal import JsonLog
from circadia.adapters.room_api import RequestDecoder
from circadia.adapters.topics import MqttTopic
from circadia.adapters.zigbee import ZigbeeSensors, payload_diagnostics
from circadia.application import Delivery, Engine, Journal
from circadia.config import Config, HueScene
from circadia.domain import (
    Event,
    LightAvailabilityEvent,
    ManualLightChangeEvent,
    ModeEvent,
    Policy,
    SensorAvailabilityEvent,
    SensorReportEvent,
    TickEvent,
    ZigbeeBridgeAvailabilityEvent,
    active_scene,
    reason,
)
from circadia.simulation import (
    NoPublisher,
    RecordingLights,
    TraceFrame,
    VirtualClock,
    read_trace,
)
from circadia.wiring import assemble


@dataclass(frozen=True)
class Visit:
    day: date
    at: time
    lux: float | None
    mode: str | None
    presence: bool


class _LampPreview(TypedDict):
    name: str
    scene: str
    brightness: float
    kelvin: int | None
    color: str | None


class _RoomPreview(TypedDict):
    room: str
    label: str
    target: str
    scene: str | None
    reason: str
    threshold_lux: float | None
    schedule: dict[str, str]
    lamps: list[_LampPreview]


class _Arrival(TypedDict):
    room: str
    at: str
    mode: str | None
    target: str
    reason: str
    lux: float | None
    threshold_lux: float | None
    commands: list[tuple[str, CommandPayload]]


async def simulate(config: Config, room: str, visit: Visit) -> _Arrival:
    return await _simulate(config, room, visit, config.policies()[room])


async def simulate_home(
    config: Config, day: date, at: time, lux: float, *, occupied: bool
) -> list[_RoomPreview]:
    """Compare independent entries at the same instant, starting with unlit rooms."""
    local = datetime.combine(day, at, tzinfo=ZoneInfo(config.timezone))
    rooms: list[_RoomPreview] = []
    for room, policy in config.policies().items():
        decision = "vacant"
        command = None
        if occupied:
            visit = Visit(day, at, lux, None, presence=policy.sensors == policy.presence)
            arrival = await _simulate(config, room, visit, policy)
            decision = arrival["reason"]
            if arrival["commands"]:
                command = arrival["commands"][-1][1]
        rooms.append(
            {
                "room": room,
                "label": config.rooms[room].label,
                "target": policy.scene_at(local),
                "scene": command["scene"] if command else None,
                "reason": decision,
                "threshold_lux": policy.daylight,
                "schedule": _schedule(policy, day),
                "lamps": _lamps(config, room, command) if command else [],
            }
        )
    return rooms


async def replay(config: Config, path: Path, start: datetime) -> None:
    if start.tzinfo is None:
        raise ValueError("Replay start needs a UTC offset")
    clock = VirtualClock(start, ZoneInfo(config.timezone))
    log = JsonLog(clock)
    lights = RecordingLights()
    world = _TraceWorld(config, clock, log)
    with (
        assemble(
            config=config, clock=clock, lights=lights, publisher=NoPublisher(), journal=log
        ) as container,
        payload_diagnostics(log),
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


def _schedule(policy: Policy, day: date) -> dict[str, str]:
    return {start.isoformat(timespec="seconds"): scene for start, scene in policy.schedule_on(day)}


def _lamps(config: Config, room: str, command: CommandPayload) -> list[_LampPreview]:
    scene = command["scene"]
    if scene is None:
        return []
    lamps: list[_LampPreview] = []
    for name, lamp in config.rooms[room].settings.lamps.items():
        zone = command.get("zones", {}).get(str(lamp.hue))
        target = zone["scene"] if zone else scene
        recipe = config.rooms[room].scenes[target]
        if isinstance(recipe, HueScene):
            # Native Hue scenes cannot be inspected without connecting to the bridge.
            continue
        setting = recipe[lamp.hue]
        brightness, kelvin = setting.brightness, setting.kelvin
        if brightness and not zone:
            brightness = command.get("brightness", brightness)
            if kelvin is not None:
                kelvin = command.get("kelvin", kelvin)
        lamps.append(
            {
                "name": name,
                "scene": target,
                "brightness": brightness,
                "kelvin": kelvin,
                "color": setting.color,
            }
        )
    return lamps


async def _simulate(config: Config, room: str, visit: Visit, policy: Policy) -> _Arrival:
    zone = ZoneInfo(config.timezone)
    start = datetime.combine(visit.day, visit.at, tzinfo=zone)
    clock = VirtualClock(start, zone)
    lights = RecordingLights()
    engine = Engine({room: policy}, clock, lights, NoPublisher(), _SilentJournal())
    sensors = policy.presence if visit.presence else policy.sensors - policy.presence
    if not sensors:
        raise ValueError(f"No {'presence' if visit.presence else 'motion'} sensor in {room}")
    sensor = min(sensors)
    await engine.handle(room, ZigbeeBridgeAvailabilityEvent(True))
    for address in config.sensors_for(room):
        await engine.handle(room, SensorAvailabilityEvent(address, True))
    if visit.mode is not None:
        if visit.mode not in config.rooms[room].settings.modes:
            raise ValueError(f"Unknown mode {visit.mode} in {room}")
        await engine.handle(room, ModeEvent(visit.mode))
    if visit.lux is not None:
        source = policy.ambient.sensor or sensor
        await engine.handle(room, SensorReportEvent(source, None, visit.lux))
    await engine.handle(room, SensorReportEvent(sensor, True))
    state = engine.states[room]
    return {
        "room": room,
        "at": start.isoformat(),
        "mode": visit.mode,
        "target": active_scene(policy, state, start),
        "reason": reason(policy, state, 0),
        "lux": state.lux,
        "threshold_lux": policy.daylight,
        "commands": [(name, command_payload(cmd)) for name, cmd in lights.commands],
    }


class _SilentJournal:
    def record(self, kind: str, room: str, **fields: object) -> None:
        """A single visit returns a structured decision directly."""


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
            manual = frame.manual
            light = None if manual.light is None else self._light(manual.room, manual.light)
            if manual.room not in self._config.rooms:
                raise ValueError(f"Unknown room {manual.room}")
            return [(manual.room, ManualLightChangeEvent(manual.on, light, manual.properties))]
        if link := frame.connectivity:
            light = self._light(link.room, link.light)
            return [(link.room, LightAvailabilityEvent(light, link.online))]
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
