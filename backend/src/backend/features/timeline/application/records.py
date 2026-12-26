from typing import Protocol

from circadia.adapters.timeline import (
    EventFilter,
    Household,
    Page,
    Period,
    PeriodFilter,
    Snapshot,
    SpeakerReport,
    Stay,
    StayFilter,
)


class Records(Protocol):
    async def events(self, filters: EventFilter, *, after: int, limit: int) -> Page:
        """Return committed observations in delivery order."""

    async def state(self, room: str | None) -> Snapshot:
        """Read current state and its cursor from a single snapshot."""

    async def periods(
        self, filters: PeriodFilter, *, offset: int, limit: int
    ) -> tuple[Period, ...]:
        """Return complete periods overlapping the query window."""

    async def people(self) -> Household:
        """Read the most recent private presence evidence."""

    async def stays(
        self, filters: StayFilter, *, offset: int, limit: int
    ) -> tuple[Stay, ...]:
        """Trace arrivals, departures and room visits for authorized clients."""

    async def speaker(self, report: SpeakerReport) -> None:
        """Publish a validated external observation to the recorder."""

    async def request(self, room: str, body: bytes) -> None:
        """Publish a validated, non-retained intent or raise InvalidIntentError."""
