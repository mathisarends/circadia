"""Outbound boundaries implemented by runtime adapters."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ambient_light_engine.domain.models import DomainCommand, DomainEvent


class Clock(Protocol):
    def now(self) -> datetime: ...


class EventSource(Protocol):
    async def events(self) -> object: ...


class CommandHandler(Protocol):
    async def execute(self, command: DomainCommand) -> None: ...


class EventLog(Protocol):
    async def record(self, event: DomainEvent, commands: list[DomainCommand]) -> None: ...
