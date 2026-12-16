from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from .controls import Signal


class EventKind(StrEnum):
    SENSOR_REPORT = "sensor_report"
    ZIGBEE_BRIDGE_AVAILABILITY = "zigbee_bridge_availability"
    SENSOR_AVAILABILITY = "sensor_availability"
    MANUAL_LIGHT_CHANGE = "manual_light_change"
    LIGHT_AVAILABILITY = "light_availability"
    OFF_REQUESTED = "off_requested"
    SCENE_REQUESTED = "scene_requested"
    PAUSE_AUTOMATIC_SCENES = "pause_automatic_scenes"
    RESUME_AUTOMATIC_SCENES = "resume_automatic_scenes"
    MODE = "mode"
    CONTEXT = "context"
    TICK = "tick"


@dataclass(frozen=True)
class SensorReportEvent:
    sensor: str
    active: bool | None
    lux: float | None = None
    battery: float | None = None
    lux_age_seconds: float = 0
    kind: Literal[EventKind.SENSOR_REPORT] = field(default=EventKind.SENSOR_REPORT, init=False)


@dataclass(frozen=True)
class ZigbeeBridgeAvailabilityEvent:
    online: bool
    kind: Literal[EventKind.ZIGBEE_BRIDGE_AVAILABILITY] = field(
        default=EventKind.ZIGBEE_BRIDGE_AVAILABILITY, init=False
    )


@dataclass(frozen=True)
class SensorAvailabilityEvent:
    sensor: str
    online: bool
    kind: Literal[EventKind.SENSOR_AVAILABILITY] = field(
        default=EventKind.SENSOR_AVAILABILITY, init=False
    )


@dataclass(frozen=True)
class ManualLightChangeEvent:
    """Room power after the change, plus its source when Hue identifies a lamp."""

    on: bool | None = None
    light: str | None = None
    properties: frozenset[str] = frozenset()
    kind: Literal[EventKind.MANUAL_LIGHT_CHANGE] = field(
        default=EventKind.MANUAL_LIGHT_CHANGE, init=False
    )


@dataclass(frozen=True)
class LightAvailabilityEvent:
    light: str
    online: bool
    kind: Literal[EventKind.LIGHT_AVAILABILITY] = field(
        default=EventKind.LIGHT_AVAILABILITY, init=False
    )


@dataclass(frozen=True)
class OffRequestedEvent:
    kind: Literal[EventKind.OFF_REQUESTED] = field(default=EventKind.OFF_REQUESTED, init=False)


@dataclass(frozen=True)
class SceneRequestedEvent:
    scene: str
    kind: Literal[EventKind.SCENE_REQUESTED] = field(default=EventKind.SCENE_REQUESTED, init=False)


@dataclass(frozen=True)
class PauseAutomaticScenesEvent:
    kind: Literal[EventKind.PAUSE_AUTOMATIC_SCENES] = field(
        default=EventKind.PAUSE_AUTOMATIC_SCENES, init=False
    )


@dataclass(frozen=True)
class ResumeAutomaticScenesEvent:
    kind: Literal[EventKind.RESUME_AUTOMATIC_SCENES] = field(
        default=EventKind.RESUME_AUTOMATIC_SCENES, init=False
    )


@dataclass(frozen=True)
class ModeEvent:
    mode: str | None
    kind: Literal[EventKind.MODE] = field(default=EventKind.MODE, init=False)


@dataclass(frozen=True)
class ContextEvent(Signal):
    kind: Literal[EventKind.CONTEXT] = field(default=EventKind.CONTEXT, init=False)


@dataclass(frozen=True)
class TickEvent:
    """Check scheduled scenes and elapsed deadlines."""

    kind: Literal[EventKind.TICK] = field(default=EventKind.TICK, init=False)


type Event = (
    SensorReportEvent
    | ZigbeeBridgeAvailabilityEvent
    | SensorAvailabilityEvent
    | ManualLightChangeEvent
    | LightAvailabilityEvent
    | OffRequestedEvent
    | SceneRequestedEvent
    | PauseAutomaticScenesEvent
    | ResumeAutomaticScenesEvent
    | ModeEvent
    | ContextEvent
    | TickEvent
)


# What a person can ask of a room, through Circadia's MQTT interface.
type RoomRequest = (
    OffRequestedEvent
    | SceneRequestedEvent
    | PauseAutomaticScenesEvent
    | ResumeAutomaticScenesEvent
    | ModeEvent
)
