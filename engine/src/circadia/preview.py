from dataclasses import KW_ONLY, dataclass
from datetime import date, datetime, time
from typing import TypedDict
from zoneinfo import ZoneInfo

from circadia.adapters.encoding import CommandPayload, command_payload
from circadia.adapters.offline import NoPublisher, RecordingLights, VirtualClock
from circadia.application import Engine
from circadia.config import Config
from circadia.domain import (
    ModeEvent,
    SensorAvailabilityEvent,
    SensorReportEvent,
    ZigbeeBridgeAvailabilityEvent,
    active_scene,
    reason,
)


@dataclass(frozen=True, slots=True)
class Visit:
    day: date
    at: time
    _: KW_ONLY
    lux: float | None
    mode: str | None
    presence: bool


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
        raise ValueError(
            f"No {'presence' if visit.presence else 'motion'} sensor in {room}"
        )
    sensor = min(sensors)
    await engine.handle(room, ZigbeeBridgeAvailabilityEvent(online=True))
    for address in config.sensors_for(room):
        await engine.handle(room, SensorAvailabilityEvent(address, online=True))
    if visit.mode is not None:
        if visit.mode not in config.rooms[room].settings.modes:
            raise ValueError(f"Unknown mode {visit.mode} in {room}")
        await engine.handle(room, ModeEvent(visit.mode))
    if visit.lux is not None:
        source = policy.ambient.sensor or sensor
        await engine.handle(room, SensorReportEvent(source, active=None, lux=visit.lux))
    await engine.handle(room, SensorReportEvent(sensor, active=True))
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
        pass
