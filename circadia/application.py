import asyncio
from collections.abc import Awaitable, Callable, Mapping, Set
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol

from circadia.controls import DaylightControl, Inputs
from circadia.domain import (
    ApplyScene,
    Event,
    LightCommand,
    ModeEvent,
    Policy,
    RestoreManual,
    State,
    TickEvent,
    TurnOff,
    decide,
    reason,
    recheck_daylight,
    with_transition,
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


@dataclass(frozen=True)
class Observation:
    policy: Policy
    before: State
    after: State
    event: Event
    command: LightCommand | None
    elapsed: float
    local: datetime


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
        self._changed_sources: set[str] = set()
        self._changed_adaptation: set[str] = set()
        self._changed_daylight_sensor: set[str] = set()
        self._observers: dict[str, Callable[[Observation], Awaitable[None]]] = {}

    def observe(self, room: str, record: Callable[[Observation], Awaitable[None]]) -> None:
        """Enable visit sampling for one room, including activity that repeats a reading."""
        self._observers[room] = record

    def policy(self, room: str) -> Policy:
        return self._policies[room]

    def update_policies(self, policies: Mapping[str, Policy], *, changed_scenes: Set[str]) -> None:
        """Use the new plan on subsequent events, with the current room state."""
        for room, candidate in policies.items():
            current = self._policies[room]
            if current.ambient != candidate.ambient or current.daylight != candidate.daylight:
                self._changed_daylight.add(room)
            if current.rules.sources != candidate.rules.sources:
                self._changed_sources.add(room)
            if current.rules.adaptive != candidate.rules.adaptive:
                self._changed_adaptation.add(room)
            if current.ambient.sensor != candidate.ambient.sensor:
                self._changed_daylight_sensor.add(room)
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
            if (
                old.schedule_scene_at_last_write in pending
                or old.applied_scene in pending
                or any(choice.scene in pending for choice in old.context.zones.applied)
            ):
                state = replace(old, schedule_scene_at_last_write=None)
            if old.requested_scene is not None and old.requested_scene.scene in pending:
                state = replace(state, scene_override="manual")
            pending.clear()
            policy = self._policies[room]
            if room in self._changed_daylight:
                state = recheck_daylight(policy, state)
                self._changed_daylight.remove(room)
            if room in self._changed_sources:
                self._changed_sources.remove(room)
                mode = None if state.context.inputs.winner else state.context.mode
                state = state.with_context(inputs=Inputs(), mode=mode)
            if room in self._changed_daylight_sensor:
                self._changed_daylight_sensor.remove(room)
                state = state.with_context(control=replace(state.context.control, at=None))
            if room in self._changed_adaptation:
                self._changed_adaptation.remove(room)
                # New settings continue from the confirmed levels and the last reading.
                if policy.rules.adaptive is None:
                    state = state.with_context(control=DaylightControl())
                    if old.context.control.applied:
                        state = replace(state, schedule_scene_at_last_write=None)
            state, command = decide(policy, state, event, now, local)
            if command is not None:
                trigger = (
                    ModeEvent(state.context.mode)
                    if old.context.mode != state.context.mode
                    else event
                )
                command = with_transition(command, policy, state, trigger)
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
            if room in self._observers:
                await self._observers[room](
                    Observation(policy, old, state, event, command, now, local)
                )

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
        if isinstance(command, RestoreManual):
            return replace(
                state.with_context(recovery=None, fading_until=None),
                light_on=state.light_on if power is None else power,
                automatic_scene_retry_at=None,
            )
        if isinstance(command, ApplyScene):
            control = state.context.control
            plan = self._policies[room].rules.adaptive
            if not command.levels or not plan:
                control = replace(control, applied=None, next_at=0)
            elif not command.only or command.levels != control.applied:
                # Zone-only writes leave the independent daylight cadence alone.
                pause_seconds = max(plan.interval_seconds, command.transition_seconds)
                control = control.confirm(
                    plan, command.levels, now, next_at=self._clock.elapsed() + pause_seconds
                )
            return replace(
                state,
                context=replace(
                    state.context,
                    fading_until=None,
                    recovery=None,
                    zones=replace(state.context.zones, applied=command.zones),
                    control=control,
                ),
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
            state.with_context(
                fading_until=until,
                ambient=None,
                recovery=None,
                control=replace(state.context.control, applied=None, next_at=0),
            ),
            light_on=False,
            applied_scene=None,
            automatic_scene_retry_at=None,
            turn_off_retry_at=None,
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
