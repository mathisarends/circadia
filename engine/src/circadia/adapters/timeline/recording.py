from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from circadia.adapters.timeline.events import (
    Activity,
    Availability,
    Boundary,
    Light,
    Recording,
)
from circadia.adapters.timeline.store import EventStore
from circadia.adapters.timeline.writer import Writer
from circadia.application import Clock, Journal
from circadia.config import Config, TimelineSettings
from circadia.domain import (
    Event,
    SensorAvailabilityEvent,
    SensorReportEvent,
    State,
    ZigbeeBridgeAvailabilityEvent,
)


class Capture:
    def __init__(self, config: Config, writer: Writer, motion_seconds: int) -> None:
        self._config = config
        self._writer = writer
        self._motion_seconds = motion_seconds

    def rebind(self, config: Config) -> None:
        self._config = config
        self._writer.emit("engine", Recording(state=Boundary.CONFIG))

    def observe(self, room: str, event: Event, previous: State) -> None:
        match event:
            case ZigbeeBridgeAvailabilityEvent(online=online):
                self._writer.emit("zigbee", Availability(online=online), room=room)
            case SensorAvailabilityEvent(sensor=sensor, online=online):
                self._writer.emit(
                    "zigbee",
                    Availability(online=online),
                    room=room,
                    device=self._config.device_name(sensor),
                )
            case SensorReportEvent(sensor=sensor, active=active) if active is not None:
                if (
                    not previous.zigbee_bridge_online
                    or sensor not in previous.online_sensors
                ):
                    return
                policy = self._config.rooms[room].policy
                if sensor in policy.sensors:
                    activity = Activity(
                        detector="presence" if sensor in policy.presence else "motion",
                        active=active,
                        hold_seconds=self._motion_seconds,
                    )
                    self._writer.emit(
                        "zigbee",
                        activity,
                        room=room,
                        device=self._config.device_name(sensor),
                    )

    def lamp(self, room: str, lamp: str, light: Light) -> None:
        name = self._config.lamp_names(room).get(lamp, lamp)
        self._writer.emit("hue", light, room=room, device=name)


@asynccontextmanager
async def recording(
    config: Config, clock: Clock, log: Journal
) -> AsyncGenerator[Capture | None]:
    settings = TimelineSettings()
    if settings.timeline is None:
        yield None
    else:
        store = EventStore(settings.timeline, keep_days=settings.keep_days)
        writer = Writer(store, clock, log)
        async with writer.running():
            yield Capture(config, writer, settings.motion_seconds)
