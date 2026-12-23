from abc import ABC, abstractmethod

from .home import Home


class HomeRepository(ABC):
    @abstractmethod
    async def get(self) -> Home | None:
        """Return the saved home, or None before the first save."""

    @abstractmethod
    async def save(self, home: Home) -> None:
        """Replace the saved home."""
