from abc import ABC, abstractmethod

from backend.features.home.domain.home import Home


class HomeRepository(ABC):
    @abstractmethod
    async def get(self) -> Home | None:
        """Return the saved home, or None before the first save."""

    @abstractmethod
    async def save(self, home: Home) -> None:
        """Replace the saved home."""
