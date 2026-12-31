from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from datetime import date

from backend.features.home.domain import (
    Home,
    HomeChange,
    LampId,
    Light,
    RoomClimate,
    RoomId,
    SensorId,
)
from circadia.day import DayEvent, DayStep


class HomeStore(ABC):
    @abstractmethod
    async def load(self) -> Home: ...

    @abstractmethod
    async def reload(self) -> Home | None:
        """Return the home if somebody else changed it validly since the last read."""

    @abstractmethod
    async def change(self, change: HomeChange) -> Home: ...


class DayPreview(ABC):
    @abstractmethod
    async def simulate(
        self, day: date | None, events: Sequence[DayEvent]
    ) -> list[DayStep]:
        """Run the saved plan with virtual devices, using the home date by default."""


class RoomPreview(ABC):
    @abstractmethod
    async def hold(self, room_id: RoomId) -> None: ...

    @abstractmethod
    async def show(self, room_id: RoomId, lights: Mapping[LampId, Light]) -> None: ...

    @abstractmethod
    async def release(self, room_id: RoomId) -> None:
        """Give the lamps back to the automation once nobody holds the room."""


class ClimateReports(ABC):
    @abstractmethod
    async def latest(self) -> Mapping[str, RoomClimate] | None:
        """Return None if the measured rooms changed while reading."""


class OutsideWorld(ABC):
    @abstractmethod
    def advance(self) -> None:
        """Bring lamps and sensors up to the current time."""

    @abstractmethod
    def report_motion(self, sensor_id: SensorId) -> None: ...

    @abstractmethod
    def leave(self, room_id: RoomId) -> None: ...

    @abstractmethod
    def switch_lamp(self, lamp_id: LampId, *, is_on: bool) -> None: ...


class HomeClock(ABC):
    @abstractmethod
    def minute(self) -> float:
        """Return the minutes since midnight at the home."""

    @abstractmethod
    def elapsed_seconds(self) -> float:
        """Return seconds that never jump back."""
