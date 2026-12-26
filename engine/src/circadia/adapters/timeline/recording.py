from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from copy import replace
from datetime import datetime

from circadia import heating
from circadia.adapters.timeline.events import (
    Activity,
    Availability,
    Boundary,
    Climate,
    Entry,
    Heating,
    Intent,
    Kind,
    Light,
    Lighting,
    Media,
    Origin,
    PersonPresence,
    Recording,
    Thermostat,
)
from circadia.adapters.timeline.phones import Profiles
from circadia.adapters.timeline.speech import SpeakerReport
from circadia.adapters.timeline.store import EventStore
from circadia.adapters.timeline.writer import Writer
from circadia.application import REQUEST_ID, Clock, Journal
from circadia.config import Config, TimelineSettings
from circadia.domain import (
    Event,
    SensorAvailabilityEvent,
    SensorReportEvent,
    State,
    ZigbeeBridgeAvailabilityEvent,
)

_REFRESH_SECONDS = 3600


class Capture:
    def __init__(
        self,
        config: Config,
        writer: Writer,
        motion_seconds: int,
        *,
        simulated: bool,
        publish_events: bool = False,
    ) -> None:
        self._publish = publish_events
        self._simulated = simulated
        self._readings: dict[tuple[str, Kind], Lighting | Climate] = {}
        self._targets: dict[str, heating.Target] = {}
        self._media: dict[str, tuple[Media, float]] = {}
        self._config = config
        self._writer = writer
        self._writer.subscribe(self._committed)
        self._motion_seconds = motion_seconds
        self._profiles: Profiles | None = None
        self._writer.subscribe(self._refresh_phones)

    def publish_to(self, listener: Callable[[list[Entry]], None]) -> None:
        if self._publish:
            self._writer.subscribe(listener)

    def rebind(self, config: Config) -> None:
        self._config = config
        self._clear()
        self._writer.emit("engine", Recording(state=Boundary.CONFIG))

    def observe(self, room: str, event: Event, previous: State) -> None:
        if REQUEST_ID.get() is not None:
            self._writer.emit("mqtt", Intent(action=event.kind), room=room)
        match event:
            case ZigbeeBridgeAvailabilityEvent(online=online):
                self._writer.emit("zigbee", Availability(online=online), room=room)
            case SensorAvailabilityEvent(sensor=sensor, online=online):
                if sensor not in self._config.rooms[room].policy.sensors:
                    return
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

    def state(self, room: str, state: State) -> None:
        lighting = Lighting(
            on=state.light_on,
            scene=state.applied_scene,
            mode=state.context.mode,
            manual=state.adjusted_by_hand,
            simulated=self._simulated,
        )
        self._changed(room, "engine", lighting)
        if self._config.rooms[room].policy.climate:
            inside = state.climate.inside
            climate = Climate(
                temperature=inside.temperature.value if inside.temperature else None,
                humidity=inside.humidity.value if inside.humidity else None,
            )
            self._changed(room, "zigbee", climate)

    def heat(self, room: str, event: heating.Event, target: heating.Target) -> None:
        if isinstance(event, heating.ThermostatReportEvent):
            reading = Thermostat(
                setpoint=event.temperature,
                measured=event.local_temperature,
                switched_off=event.switched_off,
            )
            self._writer.emit(
                "zigbee",
                reading,
                room=room,
                device=self._config.device_name(event.thermostat),
            )
        if self._targets.get(room) != target:
            self._targets[room] = target
            self._writer.emit(
                "engine",
                Heating(temperature=target.temperature, reason=target.reason),
                room=room,
            )

    def profiles(self, clock: Clock) -> Profiles | None:
        def report(presence: PersonPresence) -> None:
            self._writer.emit("fritz", presence)

        self._profiles = None
        if self._config.home.presence.people:
            self._profiles = Profiles(self._config, clock, report)
        return self._profiles

    def speaker(self, body: bytes, now: datetime) -> None:
        report = SpeakerReport.model_validate_json(body)
        self._writer.enqueue(report.observation(self._config, now))

    def media(self, room: str, device: str, reading: Media, *, elapsed: float) -> bool:
        previous = self._media.get(room)
        if (
            previous is not None
            and previous[0] == reading
            and elapsed - previous[1] < _REFRESH_SECONDS
        ):
            return False
        self._media[room] = (reading, elapsed)
        self._writer.emit("sonos", reading, room=room, device=device)
        return True

    def lamp(self, room: str, lamp: str, light: Light) -> None:
        if REQUEST_ID.get() is not None:
            light = replace(light, origin=Origin.REQUESTED)
        name = self._config.lamp_names(room).get(lamp, lamp)
        self._writer.emit("hue", light, room=room, device=name)

    def _committed(self, entries: list[Entry]) -> None:
        for entry in entries:
            if (
                isinstance(entry.event.payload, Recording)
                and entry.event.payload.state == Boundary.GAP
            ):
                self._clear()
                return

    def _clear(self) -> None:
        self._media.clear()
        self._readings.clear()
        self._targets.clear()

    def _changed(self, room: str, source: str, value: Climate | Lighting) -> None:
        key = (room, value.kind)
        if self._readings.get(key) != value:
            self._readings[key] = value
            self._writer.emit(source, value, room=room)

    def _refresh_phones(self, entries: list[Entry]) -> None:
        if self._profiles is None:
            return
        for entry in entries:
            signal = entry.event.payload
            if isinstance(signal, Recording) and signal.state == Boundary.GAP:
                self._profiles.refresh()
                return


@asynccontextmanager
async def recording(
    config: Config, clock: Clock, log: Journal, *, simulated: bool
) -> AsyncGenerator[Capture | None]:
    settings = TimelineSettings()
    if settings.timeline is None:
        yield None
    else:
        store = EventStore(settings.timeline, keep_days=settings.keep_days)
        writer = Writer(store, clock, log)
        async with writer.running():
            yield Capture(
                config,
                writer,
                settings.motion_seconds,
                simulated=simulated,
                publish_events=settings.publish_events,
            )
