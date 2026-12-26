import asyncio
from collections.abc import Callable, KeysView, Mapping, Set
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol

from circadia.domain import (
    OFF,
    ApplyScene,
    DaylightControl,
    Dim,
    Event,
    Inputs,
    LightCommand,
    ModeEvent,
    Policy,
    Recovery,
    RestoreManual,
    RoomClimate,
    State,
    TickEvent,
    TurnOff,
    Undim,
    decide,
    reason,
    rebind,
    recheck_daylight,
    with_transition,
)

type Delivery = tuple[str, Event]

REQUEST_ID = ContextVar[str | None]("request_id", default=None)

_LIGHT_RETRY_DELAY_SECONDS = 5


class Clock(Protocol):
    def elapsed(self) -> float:
        """Return monotonic seconds for measuring intervals and deadlines."""

    def local(self) -> datetime:
        """Return the current time in the configured time zone for scene selection."""


class Lights(Protocol):
    async def apply(self, room: str, command: LightCommand) -> bool | None:
        """Return the observed power if known, or raise LightUnavailable."""


class Publisher(Protocol):
    async def publish(self, room: str, state: State) -> None:
        """Publish the latest room state to observers if publishing is configured."""


class Journal(Protocol):
    def record(self, kind: str, room: str, **fields: object) -> None:
        """Record an event by kind and room with any structured fields supplied."""


class LightUnavailable(Exception):
    pass


class Engine:
    def __init__(
        self,
        policies: Mapping[str, Policy],
        clock: Clock,
        lights: Lights,
        publisher: Publisher,
        journal: Journal,
    ) -> None:
        self._policies: Mapping[str, Policy] = {}
        self.states: dict[str, State] = {}
        self._clock = clock
        self._lights = lights
        self._publisher = publisher
        self._journal = journal
        self.observe_state: Callable[[str, State], None] | None = None
        self.observe_input: Callable[[str, Event, State], None] | None = None
        self._locks: dict[str, asyncio.Lock] = {}
        self._changed_scenes: dict[str, set[str]] = {}
        self._decided_with: dict[str, Policy] = {}
        self.update_policies(policies, changed_scenes={})

    @property
    def rooms(self) -> KeysView[str]:
        return self.states.keys()

    def policy(self, room: str) -> Policy:
        return self._policies[room]

    def update_policies(
        self, policies: Mapping[str, Policy], *, changed_scenes: Mapping[str, Set[str]]
    ) -> None:
        for room in self.states.keys() - policies.keys():
            del self.states[room]
        for room, candidate in policies.items():
            if room not in self.states:
                self.states[room] = State()
                self._locks.setdefault(room, asyncio.Lock())
                self._changed_scenes[room] = set()
                self._decided_with[room] = candidate
        self._policies = policies
        for room, scenes in changed_scenes.items():
            self._changed_scenes[room].update(scenes)

    async def broadcast(self, event: Event) -> None:
        for room in tuple(self.states):
            await self.handle(room, event)

    async def handle(self, room: str, event: Event) -> None:
        async with self._locks[room]:
            if room not in self.states:
                return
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
            state = _adopt(policy, self._decided_with[room], state)
            if self.observe_input is not None:
                self.observe_input(room, event, state)
            state, command = decide(policy, state, event, now, local)
            if command is not None:
                trigger = (
                    ModeEvent(state.context.mode)
                    if old.context.mode != state.context.mode
                    else event
                )
                command = with_transition(command, policy, state, trigger, local)
                state = await self._write_light(
                    room, policy, state, command=command, now=now
                )
                if room not in self.states:
                    return
            self._decided_with[room] = policy
            if state != old:
                self.states[room] = state
                if self.observe_state is not None:
                    self.observe_state(room, state)
                self._journal.record(
                    "state",
                    room,
                    event_type=type(event).__name__,
                    automatic_off=isinstance(command, TurnOff)
                    and isinstance(event, TickEvent)
                    and state.light_on is False
                    and state.turn_off_retry_at is None,
                    event=event,
                    elapsed=now,
                    reason=reason(policy, state, now),
                    state=state,
                )
                await self._publisher.publish(room, state)

    async def _write_light(
        self,
        room: str,
        policy: Policy,
        state: State,
        *,
        command: LightCommand,
        now: float,
    ) -> State:
        self._journal.record(
            "command", room, command=command, reason=reason(policy, state, now)
        )
        try:
            power = await self._lights.apply(room, command)
        except LightUnavailable as exc:
            self._journal.record("light_error", room, error=str(exc))
            retry_at = now + _LIGHT_RETRY_DELAY_SECONDS
            match command:
                case Dim():
                    return state
                case Undim():
                    recovery = Recovery(retry_at, frozenset(policy.lights))
                    return replace(
                        state.with_context(recovery=recovery),
                        automatic_scene_retry_at=retry_at,
                    )
            maybe_written = replace(
                state,
                light_on=None,
                applied_scene=None,
                schedule_scene_at_last_write=None,
                automatic_scene_retry_at=retry_at,
            )
            if isinstance(command, TurnOff):
                return replace(maybe_written, turn_off_retry_at=retry_at)
            return maybe_written
        return self._written(policy, state, command, power=power, now=now)

    def _written(
        self,
        policy: Policy,
        state: State,
        command: LightCommand,
        *,
        power: bool | None,
        now: float,
    ) -> State:
        match command:
            case Dim() | Undim():
                return state if power is None else replace(state, light_on=power)
            case RestoreManual():
                return replace(
                    state.with_context(recovery=None, fading_until=None),
                    light_on=state.light_on if power is None else power,
                    automatic_scene_retry_at=None,
                )
            case ApplyScene():
                lit = command.scene != OFF or bool(command.zones)
                control = state.context.control
                plan = policy.rules.adaptive
                zone_only_write = (
                    bool(command.only) and command.levels == control.applied
                )
                if not command.levels or not plan:
                    control = replace(control, applied=None, next_at=0)
                elif not zone_only_write:
                    pause_seconds = max(
                        plan.interval_seconds, command.transition_seconds
                    )
                    control = control.confirm(
                        plan,
                        command.levels,
                        now,
                        next_at=self._clock.elapsed() + pause_seconds,
                    )
                override = "manual" if state.requested_scene else state.scene_override
                return replace(
                    state,
                    context=replace(
                        state.context,
                        fading_until=None,
                        recovery=None,
                        zones=replace(state.context.zones, applied=command.zones),
                        control=control,
                    ),
                    light_on=lit if power is None else power,
                    applied_scene=command.scene,
                    automatic_scene_retry_at=None,
                    scene_override=override,
                )
            case TurnOff():
                if command.temporary:
                    return replace(
                        state,
                        light_on=False,
                        applied_scene=None,
                        schedule_scene_at_last_write=None,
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


def _adopt(policy: Policy, previous: Policy, state: State) -> State:
    if policy is previous:
        return state
    if policy.climate != previous.climate:
        pulse = state.climate.pulse if policy.lights == previous.lights else None
        state = state.with_context(
            climate=RoomClimate(airing=state.climate.airing, pulse=pulse)
        )
    if (policy.lights, policy.sensors, policy.presence) != (
        previous.lights,
        previous.sensors,
        previous.presence,
    ):
        state = rebind(policy, state)
    if (policy.ambient, policy.daylight) != (previous.ambient, previous.daylight):
        state = recheck_daylight(policy, state)
    if policy.rules.sources != previous.rules.sources:
        mode = None if state.context.inputs.winner else state.context.mode
        state = state.with_context(inputs=Inputs(), mode=mode)
    if policy.ambient.sensor != previous.ambient.sensor:
        state = state.with_context(control=replace(state.context.control, at=None))
    adaptive_turned_off = (
        policy.rules.adaptive is None and previous.rules.adaptive is not None
    )
    if adaptive_turned_off:
        if state.context.control.applied:
            state = replace(state, schedule_scene_at_last_write=None)
        state = state.with_context(control=DaylightControl())
    return state


@dataclass(frozen=True, slots=True)
class _Queued:
    event: Event
    request_id: str | None = None


class RoomInbox:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._queues: dict[str, asyncio.Queue[_Queued]] = {
            room: asyncio.Queue() for room in engine.rooms
        }
        self._busy: set[str] = set()
        self._workers: asyncio.TaskGroup | None = None

    def put_all(self, event: Event) -> None:
        for room in self._queues:
            self.put(room, event)

    def put(self, room: str, event: Event, *, request_id: str | None = None) -> None:
        if room in self._queues:
            self._queues[room].put_nowait(_Queued(event, request_id))

    def follow_rooms(self) -> None:
        for room in self._queues.keys() - self._engine.rooms:
            retired = self._queues.pop(room)
            retired.put_nowait(_Queued(TickEvent()))
        for room in self._engine.rooms - self._queues.keys():
            self._queues[room] = asyncio.Queue()
            if self._workers is not None:
                self._workers.create_task(self._work(room, self._queues[room]))

    def tick(self) -> None:
        for room, queue in self._queues.items():
            idle = queue.empty() and room not in self._busy
            if idle:
                queue.put_nowait(_Queued(TickEvent()))

    async def run(self) -> None:
        async with asyncio.TaskGroup() as workers:
            self._workers = workers
            for room, queue in self._queues.items():
                workers.create_task(self._work(room, queue))

    async def _work(self, room: str, queue: asyncio.Queue[_Queued]) -> None:
        while True:
            item = await queue.get()
            retired = self._queues.get(room) is not queue
            if retired:
                return
            self._busy.add(room)
            token = REQUEST_ID.set(item.request_id)
            try:
                await self._engine.handle(room, item.event)
            finally:
                REQUEST_ID.reset(token)
                self._busy.discard(room)
