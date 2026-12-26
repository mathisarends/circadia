from collections import defaultdict, deque
from collections.abc import Iterable, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal, Self, TypedDict
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator

from circadia import domain, heating, thermostats
from circadia.adapters.offline import (
    DryRunLights,
    NoPublisher,
    SilentJournal,
    VirtualClock,
)
from circadia.application import Engine
from circadia.config import Config
from circadia.config.behavior import Temperature
from circadia.config.types import Lux, Model, Name

_DIAL = "virtual"


class InvalidDay(ValueError):
    pass


class DayEvent(Model):
    at: time
    kind: Literal["leave", "return", "visit", "clear", "turn"]
    room: Name | None = None
    lux: Lux | None = Field(default=None, allow_inf_nan=False)
    temperature: Temperature | None = None

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if self.at.tzinfo is not None:
            raise ValueError("Use a local time without a timezone.")
        if (self.room is None) != (self.kind in ("leave", "return")):
            raise ValueError("Only visit, clear and turn take a room.")
        if (self.temperature is not None) != (self.kind == "turn"):
            raise ValueError("Only turn takes a temperature.")
        if self.lux is not None and self.kind != "visit":
            raise ValueError("Only visit takes a light level.")
        return self


class DayStep(TypedDict):
    at: str
    phase: str | None
    room: str
    scheduled_scene: str | None
    scene: str | None
    lighting_reason: str | None
    temperature: float | None
    heating_reason: str | None
    away: bool | None


async def simulate_day(
    config: Config, day: date, events: Iterable[DayEvent]
) -> list[DayStep]:
    if day.year in (date.min.year, date.max.year):
        raise InvalidDay("Choose a day with a preceding and a following year.")
    zone = ZoneInfo(config.timezone)
    clock = VirtualClock(datetime.combine(day, time(), zone), zone)
    timeline = _timeline(config, day, events, clock=clock)
    world = _Home(config, clock)
    await world.start()
    result = []
    previous: dict[str, DayStep] = {}
    for due in sorted(timeline):
        while clock.seconds < due:
            deadline = min(world.deadlines(), default=due)
            clock.seconds = min(due, deadline)
            if clock.seconds < due:
                await world.tick()
                result.extend(world.changes(previous))
        if clock.local().date() == day:
            for event in timeline[due]:
                await world.apply(event)
            await world.tick()
            result.extend(world.changes(previous))
    return result


def _timeline(
    config: Config, day: date, events: Iterable[DayEvent], *, clock: VirtualClock
) -> dict[float, list[DayEvent]]:

    def elapsed(at: time) -> float:
        local = datetime.combine(day, at, clock.zone)
        return (local.astimezone(UTC) - clock.start).total_seconds()

    end = datetime.combine(day + timedelta(days=1), time(), clock.zone)
    length = (end.astimezone(UTC) - clock.start).total_seconds()
    timeline: dict[float, list[DayEvent]] = defaultdict(list)
    timeline[length] = []
    for seconds in range(0, int(length), 3600):
        timeline[seconds] = []
    starts = set(config.phase_starts(day).values())
    for policy in (*config.policies().values(), *config.heating.values()):
        starts.update(at for at, _ in policy.schedule_on(day))
    for start in starts:
        for fold in (0, 1):
            timeline[elapsed(start.replace(fold=fold))] = []
    for event in events:
        seconds = elapsed(event.at)
        local = (clock.start + timedelta(seconds=seconds)).astimezone(clock.zone)
        if local.time() != event.at or local.date() != day:
            raise InvalidDay(f"{event.at} does not exist on {day} in {clock.zone}")
        if event.room is not None:
            rooms = config.heating if event.kind == "turn" else config.rooms
            if event.room not in rooms:
                raise InvalidDay(
                    f"Cannot {event.kind} in {event.room}. "
                    f"Choose from {', '.join(rooms)}."
                )
        timeline[seconds].append(event)
    return timeline


class _Radiators:
    def __init__(self) -> None:
        self.reports: deque[tuple[str, heating.ThermostatReportEvent]] = deque()

    async def apply(self, room: str, command: heating.HeatingCommand) -> None:
        if isinstance(command, heating.SetTemperature):
            self.reports.append(
                (room, heating.ThermostatReportEvent(_DIAL, command.temperature))
            )


class _Home:
    def __init__(self, config: Config, clock: VirtualClock) -> None:
        self._clock = clock
        self._config = config
        self._phase = config.phase_clock()
        self._lights = Engine(
            config.policies(), clock, DryRunLights(), NoPublisher(), SilentJournal()
        )
        self._radiators = _Radiators()
        plans = {
            name: replace(plan, thermostats=frozenset({_DIAL}))
            for name, plan in config.heating.items()
        }
        self._heat = thermostats.HeatingEngine(
            plans, clock, self._radiators, SilentJournal()
        )

    async def start(self) -> None:
        await self._lights.broadcast(domain.ZigbeeBridgeAvailabilityEvent(online=True))
        for room in self._config.rooms:
            for address in self._config.sensors_for(room):
                await self._lights.handle(
                    room, domain.SensorAvailabilityEvent(address, online=True)
                )
        await self._heat.broadcast(heating.BridgeAvailabilityEvent(online=True))
        for room, plan in self._config.heating.items():
            value = plan.temperature_at(self._clock.local())
            await self._heat.handle(room, heating.ThermostatReportEvent(_DIAL, value))

    async def apply(self, event: DayEvent) -> None:
        room = event.room
        if room is None:
            await self._heat.broadcast(heating.PresenceEvent(event.kind == "return"))
            if event.kind == "leave":
                states = self._lights.states
                for name, state in states.items():
                    if state.occupied:
                        await self._clear(name)
        elif event.kind == "turn":
            await self._heat.handle(
                room, heating.ThermostatReportEvent(_DIAL, event.temperature)
            )
        elif event.kind == "clear":
            await self._clear(room)
        else:
            policy = self._lights.policy(room)
            sensor = min(policy.presence or policy.sensors)
            if event.lux is not None:
                source = policy.ambient.sensor or sensor
                await self._lights.handle(
                    room, domain.SensorReportEvent(source, active=None, lux=event.lux)
                )
            await self._lights.handle(
                room, domain.SensorReportEvent(sensor, active=True)
            )
        await self._confirm()

    async def tick(self) -> None:
        await self._lights.broadcast(domain.TickEvent())
        await self._heat.broadcast(heating.TickEvent())
        await self._confirm()

    def deadlines(self) -> Iterator[float]:
        states = self._lights.states
        for name, state in states.items():
            reading = state.context.ambient
            if reading and state.occupied and not state.light_on:
                expiry = reading.at + self._lights.policy(name).ambient.max_age_seconds
                if expiry >= self._clock.seconds:
                    yield expiry + timedelta.resolution.total_seconds()
            for due in (state.vacancy_deadline, state.context.fading_until):
                if due is not None and due > self._clock.seconds:
                    yield due
        heating_states = self._heat.states
        for radiator in heating_states.values():
            until = radiator.hold.until if radiator.hold else None
            for due in (radiator.away_at, until):
                if due is not None and due > self._clock.seconds:
                    yield due

    def changes(self, previous: dict[str, DayStep]) -> Iterator[DayStep]:
        local = self._clock.local()
        phase = self._phase(local)
        heating_states = self._heat.states
        away = next((state.away for state in heating_states.values()), None)
        light_states = self._lights.states
        targets = self._heat.targets
        for room in self._config.room_names:
            plan = self._config.rooms.get(room)
            lights = light_states.get(room)
            heat = targets.get(room)
            why = None
            if lights and plan:
                why = domain.reason(plan.policy, lights, self._clock.elapsed())
                if why == "unknown_presence":
                    why = "vacant"
            step = DayStep(
                at=local.isoformat(),
                phase=phase,
                room=room,
                scheduled_scene=plan.policy.scene_at(local) if plan else None,
                scene=lights.applied_scene if lights else None,
                lighting_reason=why,
                temperature=heat.temperature if heat else None,
                heating_reason=heat.reason if heat else None,
                away=away,
            )
            if room not in previous or step != {**previous[room], "at": step["at"]}:
                previous[room] = step
                yield step

    async def _confirm(self) -> None:
        reports = self._radiators.reports
        while reports:
            await self._heat.handle(*reports.popleft())

    async def _clear(self, room: str) -> None:
        for sensor in self._lights.policy(room).presence:
            await self._lights.handle(
                room, domain.SensorReportEvent(sensor, active=False)
            )
