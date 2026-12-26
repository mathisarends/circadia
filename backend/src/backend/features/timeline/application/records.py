from typing import Protocol

from circadia.adapters.timeline import EventFilter, Page, Period, PeriodFilter, Snapshot


class Records(Protocol):
    async def events(self, filters: EventFilter, *, after: int, limit: int) -> Page:
        """Return committed observations in delivery order."""

    async def state(self, room: str | None) -> Snapshot:
        """Read current state and its cursor from a single snapshot."""

    async def periods(
        self, filters: PeriodFilter, *, offset: int, limit: int
    ) -> tuple[Period, ...]:
        """Return complete periods overlapping the query window."""

    async def request(self, room: str, body: bytes) -> None:
        """Publish a validated, non-retained intent or raise InvalidIntentError."""
