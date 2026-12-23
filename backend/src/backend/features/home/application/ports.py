from abc import ABC, abstractmethod
from collections.abc import Mapping

from backend.features.home.domain import Home, HomeChange, LampId, Light, RoomId, SensorId


class HomeStore(ABC):
    @abstractmethod
    async def load(self) -> Home:
        """Read the home. Raise HomeRejectedError when it is invalid."""

    @abstractmethod
    async def reload(self) -> Home | None:
        """Return the home if somebody else changed it validly since the last read."""

    @abstractmethod
    async def change(self, change: HomeChange) -> Home:
        """Save only what differs and return the result, or raise HomeRejectedError."""


class RoomPreview(ABC):
    @abstractmethod
    async def hold(self, room_id: RoomId) -> None:
        """Keep the automation away from the lamps of a room."""

    @abstractmethod
    async def show(self, room_id: RoomId, lights: Mapping[LampId, Light]) -> None:
        """Set lamps of a held room."""

    @abstractmethod
    async def release(self, room_id: RoomId) -> None:
        """Give the lamps back to the automation once nobody holds the room."""


class OutsideWorld(ABC):
    @abstractmethod
    def report_motion(self, sensor_id: SensorId) -> None:
        """Let a sensor see somebody, or raise DeviceNotFoundError."""

    @abstractmethod
    def leave(self, room_id: RoomId) -> None:
        """Empty a room at once, or raise DeviceNotFoundError."""

    @abstractmethod
    def switch_lamp(self, lamp_id: LampId, *, is_on: bool) -> None:
        """Switch a lamp as the Hue app would, or raise DeviceNotFoundError."""


class HomeClock(ABC):
    @abstractmethod
    def minute(self) -> float:
        """Return the minutes since midnight at the home."""

    @abstractmethod
    def elapsed_seconds(self) -> float:
        """Return seconds that never jump back."""
