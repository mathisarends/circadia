import asyncio
from collections.abc import Mapping, Set
from dataclasses import replace
from datetime import datetime
from typing import Protocol

from circadia.domain import (
    ApplyScene,
    Event,
    LightCommand,
    ModeEvent,
    Policy,
    State,
    TickEvent,
    TurnOff,
    decide,
    reason,
)

type Delivery = tuple[str, Event]

_LIGHT_RETRY_DELAY_SECONDS = 5


class Clock(Protocol):
    def elapsed(self) -> float:
        """Return monotonic seconds for measuring intervals and deadlines."""

    def local(self) -> datetime:
        """Return the current time in the configured time zone for scene selection."""


class Lights(Protocol):
    async def apply(self, room: str, command: LightCommand) -> bool | None:
        """Apply the command and return observed power if known, or raise LightUnavailable."""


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
        self._changed_scenes: dict[str, set[str]] = {room: set() for room in policies}
        self._changed_daylight: set[str] = set()

    def policy(self, room: str) -> Policy:
        return self._policies[room]

    def update_policies(self, policies: Mapping[str, Policy], *, changed_scenes: Set[str]) -> None:
        """Use the new plan on subsequent events, with the current room state."""
        for room, candidate in policies.items():
            current = self._policies[room]
            if current.ambient != candidate.ambient or current.daylight != candidate.daylight:
                self._changed_daylight.add(room)
        self._policies = policies
        for pending in self._changed_scenes.values():
            pending.update(changed_scenes)

    async def handle(self, room: str, event: Event) -> None:
        async with self._locks[room]:
            old = self.states[room]
            now = self._clock.elapsed()
            local = self._clock.local()
            pending = self._changed_scenes[room]
            state = old
            if old.schedule_scene_at_last_write in pending or old.applied_scene in pending:
                state = replace(old, schedule_scene_at_last_write=None)
            if old.requested_scene is not None and old.requested_scene.scene in pending:
                state = replace(state, scene_override="manual")
            pending.clear()
            policy = self._policies[room]
            if room in self._changed_daylight:
                state = _recheck_daylight(policy, state)
                self._changed_daylight.remove(room)
            state, command = decide(policy, state, event, now, local)
            if command is not None:
                command = _with_transition(command, policy, state, event)
                state = await self._write_light(room, state, command, now)
            if state != old:
                self.states[room] = state
                self._journal.record(
                    "state",
                    room,
                    event_type=type(event).__name__,
                    event=event,
                    elapsed=now,
                    reason=reason(policy, state, now),
                    state=state,
                )
                await self._publisher.publish(room, state)

    async def broadcast(self, event: Event) -> None:
        """Handle an event that concerns every room, such as a tick or a bridge outage."""
        for room in self.states:
            await self.handle(room, event)

    async def _write_light(
        self, room: str, state: State, command: LightCommand, now: float
    ) -> State:
        self._journal.record("command", room, command=command)
        try:
            power = await self._lights.apply(room, command)
        except LightUnavailable as exc:
            self._journal.record("light_error", room, error=str(exc))
            # A timed-out REST write may already have reached the Hue bridge.
            retry_at = now + _LIGHT_RETRY_DELAY_SECONDS
            state = replace(
                state,
                light_on=None,
                applied_scene=None,
                schedule_scene_at_last_write=None,
                automatic_scene_retry_at=retry_at,
            )
            if isinstance(command, TurnOff):
                return replace(state, turn_off_retry_at=retry_at)
            return state
        if isinstance(command, ApplyScene):
            return replace(
                state,
                context=replace(state.context, fading_until=None),
                light_on=True if power is None else power,
                applied_scene=command.scene,
                automatic_scene_retry_at=None,
                scene_override="manual" if state.requested_scene else state.scene_override,
            )
        until = (
            self._clock.elapsed() + command.transition_seconds
            if command.transition_seconds
            else None
        )
        return replace(
            state.with_context(fading_until=until, ambient=None),
            light_on=False,
            applied_scene=None,
            automatic_scene_retry_at=None,
        )


class RoomInbox:
    """Queue events per room, so that a slow light write only delays its own room."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._queues: dict[str, asyncio.Queue[Event]] = {
            room: asyncio.Queue() for room in engine.states
        }
        self._busy: set[str] = set()

    def put(self, room: str, event: Event) -> None:
        self._queues[room].put_nowait(event)

    def put_all(self, event: Event) -> None:
        for room in self._queues:
            self.put(room, event)

    def tick(self) -> None:
        """Let idle rooms check their deadlines.

        Behind a pending write, a tick could run before a movement that arrived after it and
        switch off the light. Busy rooms therefore skip it and check at the next tick.
        """
        for room, queue in self._queues.items():
            if queue.empty() and room not in self._busy:
                queue.put_nowait(TickEvent())

    async def run(self) -> None:
        """Handle events until cancelled, in order within each room."""
        async with asyncio.TaskGroup() as workers:
            for room in self._queues:
                workers.create_task(self._work(room))

    async def _work(self, room: str) -> None:
        while True:
            event = await self._queues[room].get()
            self._busy.add(room)
            try:
                await self._engine.handle(room, event)
            finally:
                self._busy.discard(room)


def _recheck_daylight(policy: Policy, state: State) -> State:
    ambient = state.context.ambient
    if ambient is None or policy.ambient.sensor not in (None, ambient.sensor):
        return state.with_context(ambient=None, lux=None)
    return state.with_context(ambient=replace(ambient, dark=ambient.lux < policy.daylight))


def _with_transition(
    command: LightCommand, policy: Policy, state: State, event: Event
) -> LightCommand:
    fades = policy.transitions
    if isinstance(command, TurnOff):
        return TurnOff(fades.leave_seconds)
    if state.light_on and not state.requested_scene and not isinstance(event, ModeEvent):
        return ApplyScene(command.scene, fades.phase_seconds)
    return ApplyScene(command.scene, fades.enter_seconds)
