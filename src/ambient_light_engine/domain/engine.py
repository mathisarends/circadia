"""Room state machine. No I/O, clocks, or async behavior live here."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from ambient_light_engine.domain.models import (
    AvailabilityEvent,
    DomainCommand,
    DomainEvent,
    ManualLightChange,
    PublishRoomState,
    RoomConfig,
    ScheduleTimer,
    SensorEvent,
    SensorKind,
    TimerExpired,
    TurnOff,
    TurnOn,
)


@dataclass
class RoomState:
    occupied_sensors: set[str] = field(default_factory=set)
    motion_sensors: set[str] = field(default_factory=set)
    illuminance: dict[str, float] = field(default_factory=dict)
    unavailable_sensors: set[str] = field(default_factory=set)
    lights_on: bool = False
    override: bool = False
    timer_generation: int = 0

    @property
    def occupied(self) -> bool:
        return bool(self.occupied_sensors or self.motion_sensors)


class AmbientEngine:
    """Pure state transition engine; timer commands are delivered later by the app."""

    def __init__(self, rooms: dict[str, RoomConfig]) -> None:
        self.rooms = rooms
        self.states = {name: RoomState() for name in rooms}

    def handle(self, event: DomainEvent) -> list[DomainCommand]:
        config = self.rooms[event.room]
        state = self.states[event.room]
        commands: list[DomainCommand] = []

        if isinstance(event, AvailabilityEvent):
            if event.available:
                state.unavailable_sensors.discard(event.sensor_id)
            else:
                state.unavailable_sensors.add(event.sensor_id)
            return [self._publish(event.room, state)]

        if isinstance(event, ManualLightChange):
            state.lights_on = event.is_on
            state.override = True
            state.timer_generation += 1
            return [self._publish(event.room, state)]

        if isinstance(event, SensorEvent):
            if event.kind is SensorKind.PRESENCE and isinstance(event.value, bool):
                if event.value:
                    state.occupied_sensors.add(event.sensor_id)
                else:
                    state.occupied_sensors.discard(event.sensor_id)
            elif event.kind is SensorKind.MOTION and isinstance(event.value, bool):
                if event.value:
                    state.motion_sensors.add(event.sensor_id)
                else:
                    state.motion_sensors.discard(event.sensor_id)
            elif event.kind is SensorKind.ILLUMINANCE and isinstance(event.value, (int, float)):
                state.illuminance[event.sensor_id] = float(event.value)

        if state.occupied:
            state.timer_generation += 1
            if not state.override and not state.lights_on and self._dark_enough(config, state):
                state.lights_on = True
                commands.append(TurnOn(event.room, config.target, config.scene_at(event.at)))
        elif state.lights_on and not state.unavailable_sensors:
            state.timer_generation += 1
            commands.append(
                ScheduleTimer(
                    event.room,
                    state.timer_generation,
                    event.at + timedelta(seconds=config.timeout_seconds),
                )
            )
        commands.append(self._publish(event.room, state))
        return commands

    def handle_timer(self, event: TimerExpired) -> list[DomainCommand]:
        state = self.states[event.room]
        config = self.rooms[event.room]
        if (
            event.generation != state.timer_generation
            or state.occupied
            or state.unavailable_sensors
            or not state.lights_on
            or state.override
        ):
            return []
        state.lights_on = False
        return [TurnOff(event.room, config.target), self._publish(event.room, state)]

    @staticmethod
    def _dark_enough(config: RoomConfig, state: RoomState) -> bool:
        return (
            not state.illuminance or min(state.illuminance.values()) < config.daylight_threshold_lux
        )

    @staticmethod
    def _publish(room: str, state: RoomState) -> PublishRoomState:
        return PublishRoomState(
            room,
            state.occupied,
            state.lights_on,
            state.override,
            "degraded" if state.unavailable_sensors else "healthy",
        )
