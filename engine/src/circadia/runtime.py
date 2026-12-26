from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine, Iterable
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime
from importlib.util import find_spec
from ipaddress import IPv4Address
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from circadia import heating, thermostats
from circadia.adapters.clock import SystemClock
from circadia.adapters.diagnostics import Discovery, inventory, read_room
from circadia.adapters.hue import HueLights, connect_hue
from circadia.adapters.journal import JsonLog
from circadia.adapters.mqtt import MqttGateway
from circadia.adapters.offline import DryRunLights
from circadia.adapters.radiators import Radiators
from circadia.adapters.room_api import RoomReport
from circadia.adapters.timeline import Capture, Profiles, recording
from circadia.adapters.weather import Weather
from circadia.adapters.zigbee import ZigbeeLink, mqtt_transport
from circadia.application import Engine, RoomInbox
from circadia.config import Config, HueSettings, MqttSettings, parse, read_text
from circadia.domain import AiringEvent
from circadia.wiring import assemble

_CONFIG_POLL_SECONDS = 1
_HEATING_TICK_SECONDS = 0.5

if TYPE_CHECKING or find_spec("fritzconnection") is not None:
    from circadia.adapters import fritz as FRITZBOX
else:
    FRITZBOX = None

if TYPE_CHECKING or find_spec("sonosify") is not None:
    from circadia.adapters import sonos as SONOS
else:
    SONOS = None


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


async def sonos_rooms(speaker_ip: IPv4Address | None) -> list[dict[str, str]]:
    if SONOS is None:
        raise ValueError("Install circadia[sonos] to discover speakers.")
    return await SONOS.list_speakers(speaker_ip)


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
    control_sonos: bool = False,
    path: Path | None = None,
) -> None:
    _check_integrations(config, control_sonos=control_sonos)
    clock = SystemClock(ZoneInfo(config.timezone))
    log = JsonLog(clock)
    async with recording(config, clock, log, simulated=simulate_lights) as capture:
        gateway = MqttGateway(
            config, clock, log, capture=capture, control_heating=control_heating
        )
        controls = _Controls(
            gateway=gateway,
            heating=control_heating,
            sonos=control_sonos,
            simulate_lights=simulate_lights,
            capture=capture,
        )
        await _operate(config, clock, log, controls=controls, path=path)


@dataclass(frozen=True, slots=True)
class _Controls:
    gateway: MqttGateway
    heating: bool
    sonos: bool
    simulate_lights: bool
    capture: Capture | None

    def playback(
        self, config: Config, clock: SystemClock, log: JsonLog
    ) -> SONOS.Playback | None:
        if SONOS is None:
            return None
        return SONOS.Playback(config, clock, log, control=self.sonos)


async def _operate(
    config: Config,
    clock: SystemClock,
    log: JsonLog,
    *,
    controls: _Controls,
    path: Path | None,
) -> None:
    capture = controls.capture
    async with (
        nullcontext(DryRunLights())
        if controls.simulate_lights or not config.rooms
        else connect_hue(config, clock)
    ) as lights:
        gateway = controls.gateway
        with assemble(
            config=config, clock=clock, lights=lights, publisher=gateway, journal=log
        ) as container:
            settings = container.get(MqttSettings)
            engine = container.get(Engine)
            if capture is not None:
                capture.publish_to(gateway.notify)
                engine.observe_input = capture.observe
                engine.observe_state = capture.state
                if isinstance(lights, HueLights):
                    lights.capture = capture
            inbox = RoomInbox(engine)
            household = _Household(
                config,
                clock,
                log,
                inbox,
                controls=controls,
            )
            zigbee = ZigbeeLink(
                config,
                inbox.put,
                log,
                radiators=household.radiators,
            )
            zigbee.activity = gateway.home.activity

            async def adopt(active: Config, candidate: Config) -> None:
                engine.update_policies(
                    candidate.policies(),
                    changed_scenes=_changed_scenes(active, candidate),
                )
                inbox.follow_rooms()
                if capture is not None:
                    capture.rebind(candidate)
                lights.rebind(candidate)
                household.rebind(candidate)
                zigbee.rebind(candidate)
                await gateway.rebind(candidate)

            background = [
                inbox.run(),
                zigbee.run(mqtt_transport(settings), inbox.tick),
                household.run(),
                lights.follow(inbox.put),
            ]
            if path is not None:
                background.append(_follow_file(path, config, adopt, log=log))
            await _run_alongside(background, gateway.run(engine, inbox, settings))


class _Household:
    def __init__(
        self,
        config: Config,
        clock: SystemClock,
        log: JsonLog,
        lights: RoomInbox,
        *,
        controls: _Controls,
    ) -> None:
        self._home = controls.gateway.home
        heating_api = self._home.heating
        self._inbox = heating_api.inbox
        self.radiators = Radiators(config, self._inbox, log, control=controls.heating)
        self._engine = thermostats.HeatingEngine(
            config.heating,
            clock,
            self.radiators,
            log,
            airing=lambda room, active: lights.put(room, AiringEvent(active=active)),
        )
        self._engine.report = heating_api.report
        if controls.capture is not None:
            self._engine.observe = controls.capture.heat
        self._clock = clock
        self._weather = Weather(clock, log, lights.put)
        self._weather.rebind(config)
        self._music = controls.playback(config, clock, log)
        self._capture = controls.capture
        self._phones = (
            FRITZBOX.PhoneWatch(
                config.home.presence.devices,
                self._presence,
                log,
                profiles=self._profiles(config),
            )
            if FRITZBOX is not None
            else None
        )

    def rebind(self, config: Config) -> None:
        self._engine.update_policies(config.heating)
        self._weather.rebind(config)
        if self._music is not None:
            self._music.rebind(config)
        if self._phones is not None:
            self._phones.rebind(
                config.home.presence.devices,
                profiles=self._profiles(config),
            )

    async def run(self) -> None:
        async with asyncio.TaskGroup() as group:
            if self._phones is not None:
                group.create_task(self._phones.run())
            group.create_task(self._weather.run())
            group.create_task(self._tick())
            if self._music is not None:
                group.create_task(self._music.run())
            group.create_task(self.radiators.follow_temperatures(self._clock))
            await self._inbox.run(self._engine)

    async def _tick(self) -> None:
        while True:
            await asyncio.sleep(_HEATING_TICK_SECONDS)
            if self._engine.states:
                self._inbox.put(None, heating.TickEvent())

    def _profiles(self, config: Config) -> Profiles | None:
        profiles = self._capture.profiles(self._clock) if self._capture else None
        presence = config.home.presence
        if presence.publish_people and presence.people:
            if profiles is None:
                profiles = Profiles(config, self._clock)
            profiles.live = self._home.report_person
        return profiles

    def _presence(self, event: heating.PresenceEvent) -> None:
        self._home.report_home(home=event.home)
        self._inbox.put(None, event)
        if self._music is not None:
            self._music.observe(home=event.home)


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
    *,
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
            _check_integrations(candidate)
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


def _check_integrations(config: Config, *, control_sonos: bool = False) -> None:
    missing = []
    presence = config.home.presence
    if FRITZBOX is None and (presence.devices or presence.personal_devices()):
        missing.append("fritzbox")
    if (config.home.sonos or control_sonos) and SONOS is None:
        missing.append("sonos")
    if missing:
        raise ValueError(
            f"Install circadia[{','.join(missing)}] for this configuration."
        )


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
