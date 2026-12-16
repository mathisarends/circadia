"""The shapes that travel between the server and the screens.

Plan coordinates are metres, heights metres above the floor and directions degrees
clockwise from the top of the plan. Times carry their UTC offset.
"""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from circadia_server.floorplan import Fixture

type Number = Annotated[float, Field(allow_inf_nan=False)]
type Name = Annotated[str, Field(min_length=1)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Point(Contract):
    x: Number
    y: Number


class PlacedLamp(Contract):
    kind: Literal["lamp"] = "lamp"
    id: Name
    x: Number
    y: Number
    z: Number
    facing: Number = 0.0
    fixture: Fixture = Fixture.CEILING


class PlacedSensor(Contract):
    kind: Literal["sensor"] = "sensor"
    id: Name
    x: Number
    y: Number
    z: Number
    facing: Number = 0.0


type PlacedDevice = Annotated[PlacedLamp | PlacedSensor, Field(discriminator="kind")]


class FloorplanRoom(Contract):
    """A room of the floor plan. The id of an automated room is its name in circadia.yaml."""

    id: Name
    name: str
    outline: list[Point]
    devices: list[PlacedDevice] = Field(default_factory=list)
    corridor: bool = False
    extra: bool = Field(default=False, description="Added by hand, without lamps or sensors.")


class LampStatus(Contract):
    """Unknown values are null until the bridge reports them."""

    on: bool | None = None
    brightness: float | None = Field(default=None, description="Percent, from 0 to 100.")
    kelvin: int | None = Field(default=None, description="White temperature, null in color.")
    color: str | None = Field(default=None, description="#rrggbb, null in white.")
    reachable: bool = True


class SensorStatus(Contract):
    online: bool | None = None
    active: bool | None = Field(default=None, description="Motion or presence right now.")
    lux: float | None = None
    battery: float | None = None
    reported_at: datetime | None = None


class ScheduledChange(Contract):
    at: datetime
    scene: str


class RoomStatus(Contract):
    """What the engine decided for the room and why. See docs/mqtt.md for the reasons."""

    reason: str = Field(description="Why the light is as it is, such as dark or manual.")
    observed_at: datetime | None = Field(default=None, description="When the engine published.")
    occupied: bool | None = Field(default=None, description="Null while the sensors are unsure.")
    light_on: bool | None = None
    scene: str | None = Field(default=None, description="The scene the lamps last received.")
    mode: str | None = None
    lux: float | None = Field(default=None, description="The latest light level in the room.")
    manual_override: bool = Field(default=False, description="Someone chose the light by hand.")
    off_at: datetime | None = Field(
        default=None, description="When the light goes out, unless someone moves before."
    )
    automatic_scenes_paused_until: datetime | None = None
    active_sensors: list[str] = Field(
        default_factory=list, description="Sensors that noticed someone during this visit."
    )
    unreachable_lamps: list[str] = Field(default_factory=list)
    next_change: ScheduledChange | None = Field(
        default=None, description="The next start in the schedule that brings another scene."
    )


class LampView(Contract):
    id: str
    status: LampStatus


class SensorView(Contract):
    id: str
    detects: Literal["motion", "presence", "daylight"]
    status: SensorStatus


class RoomView(Contract):
    """A room that Circadia automates, with what its lamps and sensors report right now."""

    id: str
    name: str
    scenes: list[str]
    modes: list[str]
    lamps: list[LampView]
    sensors: list[SensorView]
    status: RoomStatus | None = Field(description="Null until the engine has published it.")


class Snapshot(Contract):
    """Everything at once. The next change carries the number after `seq`."""

    seq: int
    rooms: list[RoomView]
    floorplan: list[FloorplanRoom]


class LampChanged(Contract):
    type: Literal["lamp"] = "lamp"
    seq: int
    room: str
    lamp: str
    status: LampStatus


class SensorChanged(Contract):
    type: Literal["sensor"] = "sensor"
    seq: int
    room: str
    sensor: str
    status: SensorStatus


class RoomChanged(Contract):
    type: Literal["room"] = "room"
    seq: int
    room: str
    status: RoomStatus


class FloorplanChanged(Contract):
    type: Literal["floorplan"] = "floorplan"
    seq: int
    room: FloorplanRoom


class FloorplanRemoved(Contract):
    type: Literal["floorplan_removed"] = "floorplan_removed"
    seq: int
    room: str


type Change = Annotated[
    LampChanged | SensorChanged | RoomChanged | FloorplanChanged | FloorplanRemoved,
    Field(discriminator="type"),
]


class LampPreview(Contract):
    name: str = Field(description="The lamp's name in circadia.yaml.")
    scene: str
    brightness: float = Field(description="Percent, from 0 to 100.")
    kelvin: int | None = Field(description="White temperature, null in color.")
    color: str | None = Field(description="#rrggbb, null in white.")


class RoomPreview(Contract):
    room: str
    label: str = Field(description="The name people read.")
    target: str = Field(description="The scene that the schedule names for this moment.")
    scene: str | None = Field(description="What a visit would get. Null keeps the lamps off.")
    reason: str
    threshold_lux: float | None = Field(description="Below this light level the lamps come on.")
    schedule: dict[str, str] = Field(description="Each scene of the day by its start time.")
    lamps: list[LampPreview]


class Simulation(Contract):
    """How every room would respond, computed offline. The lamps stay as they are."""

    day: date
    phase: str | None
    timezone: str
    rooms: list[RoomPreview]


class HistoryEvent(Contract):
    """A screen-safe summary. Raw hardware payloads and diagnostics stay on the engine."""

    id: int
    at: datetime
    room: str
    kind: str
    correlation_id: str | None
    action: str | None = None
    reason: str | None = None
    scene: str | None = None
    trigger: str | None = None
    lamp: str | None = None
    sensor: str | None = None
    active: bool | None = None
    lux: float | None = None
    on: bool | None = None
    online: bool | None = None
    echo: bool | None = None


class EventPage(Contract):
    events: list[HistoryEvent]
    next_after_id: int | None


class HistoricalLamp(LampStatus):
    observed_at: datetime | None = None


class HistoricalRoom(Contract):
    status: RoomStatus | None
    lamps: dict[str, HistoricalLamp]
    sensors: dict[str, SensorStatus]


class HistorySnapshot(Contract):
    rooms: dict[str, HistoricalRoom]
    last_gap: datetime | None


class WeeklyStatistics(Contract):
    room: str
    week: str = Field(description="ISO week in the home's time zone, for example 2026-W50.")
    shutoffs: int
    false_shutoffs: int = Field(
        description="Automatic shutoffs followed by fresh activity within the window."
    )
    manual_corrections: int


class Health(Contract):
    status: Literal["ok"] = "ok"


class Rejection(Contract):
    reason: str = Field(description="Which room or device does not fit, in plain words.")
