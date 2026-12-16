from dataclasses import dataclass
from datetime import date, datetime, time
from typing import TypedDict
from zoneinfo import ZoneInfo

from circadia.adapters.encoding import CommandPayload, command_payload
from circadia.adapters.offline import NoPublisher, RecordingLights, VirtualClock
from circadia.application import Engine
from circadia.config import Config, HueScene
from circadia.domain import (
    ModeEvent,
    Policy,
    SensorAvailabilityEvent,
    SensorReportEvent,
    ZigbeeBridgeAvailabilityEvent,
    active_scene,
    reason,
)


@dataclass(frozen=True)
class Visit:
    day: date
    at: time
    lux: float | None
    mode: str | None
    presence: bool


class LampPreview(TypedDict):
    name: str
    scene: str
    brightness: int | float
    kelvin: int | None
    color: str | None


class RoomPreview(TypedDict):
    room: str
    label: str
    target: str
    scene: str | None
    reason: str
    threshold_lux: float | None
    schedule: dict[str, str]
    lamps: list[LampPreview]


class Arrival(TypedDict):
    room: str
    at: str
    mode: str | None
    target: str
    reason: str
    lux: float | None
    threshold_lux: float | None
    commands: list[tuple[str, CommandPayload]]


async def simulate(config: Config, room: str, visit: Visit) -> Arrival:
    policy = config.rooms[room].policy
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


async def simulate_home(
    config: Config, day: date, at: time, lux: float, *, occupied: bool
) -> list[RoomPreview]:
    """Each room starts unlit, with no history from earlier visits."""
    local = datetime.combine(day, at, tzinfo=ZoneInfo(config.timezone))
    rooms: list[RoomPreview] = []
    for room, plan in config.rooms.items():
        policy = plan.policy
        decision = "vacant"
        command = None
        if occupied:
            visit = Visit(day, at, lux, None, presence=policy.sensors == policy.presence)
            arrival = await simulate(config, room, visit)
            decision = arrival["reason"]
            if arrival["commands"]:
                command = arrival["commands"][-1][1]
        rooms.append(
            {
                "room": room,
                "label": plan.label,
                "target": policy.scene_at(local),
                "scene": command["scene"] if command else None,
                "reason": decision,
                "threshold_lux": policy.daylight,
                "schedule": _schedule(policy, day),
                "lamps": _lamps(config, room, command) if command else [],
            }
        )
    return rooms


def _schedule(policy: Policy, day: date) -> dict[str, str]:
    return {start.isoformat(timespec="seconds"): scene for start, scene in policy.schedule_on(day)}


def _lamps(config: Config, room: str, command: CommandPayload) -> list[LampPreview]:
    scene = command["scene"]
    if scene is None:
        return []
    lamps: list[LampPreview] = []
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


class _SilentJournal:
    def record(self, kind: str, room: str, **fields: object) -> None:
        """A single visit returns a structured decision directly."""
