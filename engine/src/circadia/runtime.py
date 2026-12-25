import asyncio
from collections.abc import Awaitable, Callable, Coroutine, Iterable
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from circadia import heating, thermostats
from circadia.adapters.clock import SystemClock
from circadia.adapters.diagnostics import Discovery, inventory, read_room
from circadia.adapters.fritz import PhoneWatch
from circadia.adapters.hue import connect_hue
from circadia.adapters.journal import JsonLog
from circadia.adapters.mqtt import MqttGateway
from circadia.adapters.offline import DryRunLights
from circadia.adapters.radiators import Radiators
from circadia.adapters.room_api import RoomReport
from circadia.adapters.weather import Weather
from circadia.adapters.zigbee import ZigbeeLink, mqtt_transport
from circadia.application import Engine, RoomInbox
from circadia.config import Config, HueSettings, MqttSettings, parse, read_text
from circadia.domain import AiringEvent
from circadia.wiring import assemble

_CONFIG_POLL_SECONDS = 1


class Explanation(RoomReport):
    room: str
    active: list[str]
    scheduled_scene: str
    next_schedule_change: dict[str, str] | None
    daylight_source: str | None
    missing_sensors: list[str]
    threshold_lux: float | None


async def discover(*, include_hue: bool) -> Discovery:
    return await inventory(MqttSettings(), HueSettings() if include_hue else None)


async def explain(config: Config, room: str) -> Explanation:
    state = await read_room(room, MqttSettings())
    policy = config.rooms[room].policy
    local = datetime.now(ZoneInfo(config.timezone))
    names = {
        sensor.zigbee: key
        for key, sensor in config.rooms[room].settings.sensors.items()
    }
    active = [names.get(key, key) for key in state.get("active_sensors", [])]
    upcoming = policy.next_change(local)
    source = state.get("ambient_sensor")
    lights = config.lamp_names(room)
    return {
        "room": room,
        "active": active,
        "scheduled_scene": policy.scene_at(local),
        "next_schedule_change": {"at": upcoming.at.isoformat(), "scene": upcoming.scene}
        if upcoming
        else None,
        "daylight_source": names.get(source, source) if source is not None else None,
        "missing_sensors": sorted(
            names.get(k, k) for k in policy.sensors.difference(state.get("online", []))
        ),
        "threshold_lux": policy.daylight,
        **state,
        "manual_lights": {
            lights.get(key, key): detail
            for key, detail in state.get("manual_lights", {}).items()
        },
        "lamp_rules": {
            lights.get(key, key): detail
            for key, detail in state.get("lamp_rules", {}).items()
        },
        "unreachable_lights": [
            lights.get(key, key) for key in state.get("unreachable_lights", [])
        ],
    }


async def serve(
    config: Config,
    *,
    simulate_lights: bool = False,
    control_heating: bool = False,
    path: Path | None = None,
) -> None:
    clock = SystemClock(ZoneInfo(config.timezone))
    async with (
        nullcontext(DryRunLights())
        if simulate_lights or not config.rooms
        else connect_hue(config, clock)
    ) as lights:
        log = JsonLog(clock)
        gateway = MqttGateway(config, clock, log)
        with assemble(
            config=config, clock=clock, lights=lights, publisher=gateway, journal=log
        ) as container:
            settings = container.get(MqttSettings)
            engine = container.get(Engine)
            inbox = RoomInbox(engine)
            heat = _Heating(config, clock, log, inbox, control=control_heating)
            weather = Weather(clock, log, inbox.put)
            weather.rebind(config)
            zigbee = ZigbeeLink(config, inbox.put, log, radiators=heat.radiators)

            async def adopt(active: Config, candidate: Config) -> None:
                engine.update_policies(
                    candidate.policies(),
                    changed_scenes=_changed_scenes(active, candidate),
                )
                inbox.follow_rooms()
                lights.rebind(candidate)
                heat.rebind(candidate)
                zigbee.rebind(candidate)
                weather.rebind(candidate)
                await gateway.rebind(candidate)

            background = [
                inbox.run(),
                weather.run(),
                zigbee.run(mqtt_transport(settings), heat.with_ticks(inbox)),
                heat.run(),
                lights.follow(inbox.put),
            ]
            if path is not None:
                background.append(_follow_file(path, config, adopt, log))
            await _run_alongside(background, gateway.run(engine, inbox, settings))


class _Heating:
    def __init__(
        self,
        config: Config,
        clock: SystemClock,
        log: JsonLog,
        lights: RoomInbox,
        *,
        control: bool,
    ) -> None:
        self._inbox = thermostats.Inbox()
        self.radiators = Radiators(config, self._inbox, log, control=control)
        self._engine = thermostats.HeatingEngine(
            config.heating,
            clock,
            self.radiators,
            log,
            airing=lambda room, active: lights.put(room, AiringEvent(active=active)),
        )
        self._clock = clock
        self._phones = PhoneWatch(config.home.presence.devices, self._inbox, log)

    def rebind(self, config: Config) -> None:
        self._engine.update_policies(config.heating)
        self._phones.rebind(config.home.presence.devices)

    def with_ticks(self, lights: RoomInbox) -> Callable[[], None]:
        def tick() -> None:
            lights.tick()
            if self._engine.states:
                self._inbox.put(None, heating.TickEvent())

        return tick

    async def run(self) -> None:
        async with asyncio.TaskGroup() as group:
            group.create_task(self._phones.run())
            group.create_task(self.radiators.follow_temperatures(self._clock))
            await self._inbox.run(self._engine)


async def _run_alongside(
    background: Iterable[Coroutine[object, object, None]],
    service: Coroutine[object, object, None],
) -> None:
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(job) for job in background]
        await service
        for task in tasks:
            task.cancel()


async def _follow_file(
    path: Path,
    active: Config,
    adopt: Callable[[Config, Config], Awaitable[None]],
    log: JsonLog,
) -> None:
    last_text = None
    last_error = None
    while True:
        await asyncio.sleep(_CONFIG_POLL_SECONDS)
        try:
            text = await asyncio.to_thread(read_text, path)
            if text == last_text:
                continue
            last_text = text
            candidate = parse(text, path.name)
            if candidate.timezone != active.timezone:
                raise ValueError("Restart to change the timezone")
        except (OSError, ValueError) as exc:
            if isinstance(exc, OSError):
                last_text = None
            if str(exc) != last_error:
                last_error = str(exc)
                log.record(
                    "config_reload_rejected", "", path=str(path), error=last_error
                )
            continue
        last_error = None
        if candidate.same_as(active):
            continue
        await adopt(active, candidate)
        active = candidate
        log.record("config_reloaded", "", path=str(path))


def _changed_scenes(active: Config, candidate: Config) -> dict[str, set[str]]:
    changed = {}
    for room in active.rooms.keys() & candidate.rooms.keys():
        before, after = active.rooms[room].scenes, candidate.rooms[room].scenes
        changed[room] = {
            name
            for name in before.keys() | after.keys()
            if before.get(name) != after.get(name)
        }
    return changed
