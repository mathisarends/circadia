import asyncio
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import Protocol

from circadia.domain import Command, Event, Policy, State, decide


class Clock(Protocol):
    def elapsed(self) -> float: ...
    def local(self) -> datetime: ...


class Lights(Protocol):
    async def apply(self, room: str, command: Command) -> None: ...


class Publisher(Protocol):
    async def publish(self, room: str, state: State) -> None: ...


class Journal(Protocol):
    def record(self, kind: str, room: str, **fields: object) -> None: ...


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
        self.policies = policies
        self.states = {room: State() for room in policies}
        self.clock = clock
        self.lights = lights
        self.publisher = publisher
        self.journal = journal
        self._locks = {room: asyncio.Lock() for room in policies}

    async def handle(self, room: str, event: Event) -> None:
        async with self._locks[room]:
            old = self.states[room]
            now = self.clock.elapsed()
            state, command = decide(self.policies[room], old, event, now, self.clock.local().time())
            if command is not None:
                self.journal.record("command", room, command=command)
                try:
                    await self.lights.apply(room, command)
                except LightUnavailable as exc:
                    self.journal.record("light_error", room, error=str(exc))
                    # A timed-out REST write may already have reached the bridge.
                    state = replace(
                        state, light_on=None, scene=None, scheduled=None, retry_at=now + 5
                    )
                    if command.scene is None:
                        state = replace(state, off_at=now + 5)
                else:
                    state = replace(
                        state,
                        light_on=command.scene is not None,
                        scene=command.scene,
                        retry_at=None,
                    )
            if state != old:
                self.states[room] = state
                self.journal.record(
                    "state",
                    room,
                    event_type=type(event).__name__,
                    event=event,
                    elapsed=now,
                    state=state,
                )
                await self.publisher.publish(room, state)
