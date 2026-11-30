import asyncio
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import Protocol

from circadia.domain import Command, Event, Policy, State, decide

_LIGHT_RETRY_DELAY_SECONDS = 5


class Clock(Protocol):
    def elapsed(self) -> float:
        """Return monotonic seconds for measuring intervals and deadlines."""

    def local(self) -> datetime:
        """Return the current time in the configured time zone for scene selection."""


class Lights(Protocol):
    async def apply(self, room: str, command: Command) -> None:
        """Apply the command or raise LightUnavailable if the write cannot be confirmed."""


class Publisher(Protocol):
    async def publish(self, room: str, state: State) -> None:
        """Publish the latest room state to observers if publishing is configured."""


class Journal(Protocol):
    def record(self, kind: str, room: str, **fields: object) -> None:
        """Record an event by kind and room with any structured fields supplied."""


class LightUnavailable(Exception):
    """A write could not be confirmed."""


class Engine:
    def __init__(
        self,
        policies: Mapping[str, Policy],
        clock: Clock,
        lights: Lights,
        publisher: Publisher,
        journal: Journal,
    ) -> None:
        self._policies = policies
        self.states = {room: State() for room in policies}
        self._clock = clock
        self._lights = lights
        self._publisher = publisher
        self._journal = journal
        self._locks = {room: asyncio.Lock() for room in policies}

    async def handle(self, room: str, event: Event) -> None:
        async with self._locks[room]:
            old = self.states[room]
            now = self._clock.elapsed()
            local = self._clock.local().time()
            state, command = decide(self._policies[room], old, event, now, local)
            if command is not None:
                self._journal.record("command", room, command=command)
                try:
                    await self._lights.apply(room, command)
                except LightUnavailable as exc:
                    self._journal.record("light_error", room, error=str(exc))
                    # A timed-out REST write may already have reached the bridge.
                    retry_at = now + _LIGHT_RETRY_DELAY_SECONDS
                    state = replace(
                        state,
                        light_on=None,
                        scene=None,
                        scheduled=None,
                        retry_at=retry_at,
                        off_at=retry_at if command.scene is None else state.off_at,
                    )
                else:
                    state = replace(
                        state,
                        light_on=command.scene is not None,
                        scene=command.scene,
                        retry_at=None,
                    )
            if state != old:
                self.states[room] = state
                self._journal.record(
                    "state",
                    room,
                    event_type=type(event).__name__,
                    event=event,
                    elapsed=now,
                    state=state,
                )
                await self._publisher.publish(room, state)

    async def broadcast(self, event: Event) -> None:
        """Handle an event that concerns every room, such as a tick or a bridge outage."""
        for room in self.states:
            await self.handle(room, event)
