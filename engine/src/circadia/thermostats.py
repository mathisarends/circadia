import asyncio
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Protocol

from circadia.application import Clock, Journal
from circadia.heating import (
    Event,
    HeatingCommand,
    Policy,
    State,
    Target,
    ThermostatAvailabilityEvent,
    ThermostatReportEvent,
    decide,
    target_at,
)

type _Delivery = tuple[str | None, Event]


class Heating(Protocol):
    async def apply(self, room: str, command: HeatingCommand, /) -> None:
        """Send the command or raise HeatingUnavailable. Reports confirm it later."""


class HeatingUnavailable(Exception):
    pass


class HeatingEngine:
    def __init__(
        self,
        policies: Mapping[str, Policy],
        clock: Clock,
        heating: Heating,
        journal: Journal,
        *,
        airing: Callable[[str, bool], None] | None = None,
    ) -> None:
        self._policies = dict(policies)
        self.states = {room: State() for room in policies}
        self.targets: dict[str, Target] = {}
        self.report: Callable[[str, State, Target], None] | None = None
        self.observe: Callable[[str, Event, Target], None] | None = None
        self._clock = clock
        self._heating = heating
        self._journal = journal
        self._airing = airing

    def update_policies(self, policies: Mapping[str, Policy]) -> None:
        states = {}
        for room, policy in policies.items():
            state = self.states.get(room, State())
            if policy != self._policies.get(room):
                known = {
                    address: thermostat
                    for address, thermostat in state.thermostats.items()
                    if address in policy.thermostats
                }
                state = replace(state, thermostats=known, early=None)
            states[room] = state
        self._policies = dict(policies)
        if self._airing:
            for room, previous in self.states.items():
                active = states.get(room, State()).airing
                if previous.airing and not active:
                    self._airing(room, active)
        self.states = states
        self.targets = {
            room: self.targets[room] for room in states if room in self.targets
        }

    async def broadcast(self, event: Event) -> None:
        for room in tuple(self.states):
            await self.handle(room, event)

    async def handle(self, room: str, event: Event) -> None:
        if room not in self.states:
            return
        policy = self._policies[room]
        if (
            isinstance(event, (ThermostatReportEvent, ThermostatAvailabilityEvent))
            and event.thermostat not in policy.thermostats
        ):
            return
        local = self._clock.local()
        state, command = decide(
            policy, self.states[room], event, self._clock.elapsed(), local
        )
        if self._airing and self.states[room].airing != state.airing:
            self._airing(room, state.airing)
        previous = self.states[room]
        self.states[room] = state
        target = target_at(policy, state, local)
        if self.report is not None and (
            previous != state or self.targets.get(room) != target
        ):
            self.report(room, state, target)
        if self.observe is not None:
            self.observe(room, event, target)
        if self.targets.get(room) != target:
            self.targets[room] = target
            self._journal.record(
                "target", room, temperature=target.temperature, reason=target.reason
            )
        if command is None:
            return
        self._journal.record("command", room, command=command)
        try:
            await self._heating.apply(room, command)
        except HeatingUnavailable as exc:
            self._journal.record("heating_error", room, error=str(exc))


class Inbox:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[_Delivery] = asyncio.Queue()

    def put(self, room: str | None, event: Event) -> None:
        self._queue.put_nowait((room, event))

    async def run(self, engine: HeatingEngine) -> None:
        while True:
            room, event = await self._queue.get()
            if room is None:
                await engine.broadcast(event)
            else:
                await engine.handle(room, event)
