from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from circadia.preview import RoomPreview as PreviewData
from server.presentation.contracts import Contract


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date | None = Field(default=None, ge=date(1900, 1, 1), le=date(2100, 12, 31))
    minute: int = Field(ge=0, lt=24 * 60)
    lux: float = Field(ge=0, allow_inf_nan=False)
    occupied: bool


class SimulationResponse(BaseModel):
    day: date
    phase: str | None
    timezone: str
    rooms: tuple[PreviewData, ...]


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
