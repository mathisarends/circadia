"""Wire the long-running service and own its resources."""

import asyncio
from collections.abc import Coroutine, Iterable
from contextlib import nullcontext
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from circadia.adapters.clock import SystemClock
from circadia.adapters.hue import connect_hue
from circadia.adapters.journal import JsonLog
from circadia.adapters.mqtt import MqttGateway
from circadia.adapters.zigbee import follow_zigbee, mqtt_transport
from circadia.application import Engine, RoomInbox
from circadia.config import Config, HueScene, MqttSettings, Scene, parse_config
from circadia.simulation import DryRunLights
from circadia.wiring import assemble

_CONFIG_POLL_SECONDS = 1
_TICK_INTERVAL_SECONDS = 0.5


async def serve(
    config: Config, simulate_lights: bool = False, *, config_path: Path | None = None
) -> None:
    clock = SystemClock(ZoneInfo(config.timezone))
    log = JsonLog(clock)
    scenes = dict(config.scenes)
    # Hue and the MQTT router share the catalog for this running service.
    live = config.model_copy(update={"scenes": scenes})
    gateway = MqttGateway(live, clock, log)
    source = nullcontext(DryRunLights()) if simulate_lights else connect_hue(live, clock)
    async with source as lights:
        with assemble(
            config=config, clock=clock, lights=lights, publisher=gateway, journal=log
        ) as container:
            settings = container.get(MqttSettings)
            engine = container.get(Engine)
            inbox = RoomInbox(engine)
            await lights.start(inbox.put)
            zigbee = follow_zigbee(config, mqtt_transport(settings), inbox.put, log)
            background = [inbox.run(), zigbee, _tick_idle_rooms(inbox)]
            if config_path is not None:
                background.append(_watch_plan(config_path, config, scenes, engine, log))
            await _run_alongside(background, gateway.run(engine, inbox, settings))


async def _run_alongside(
    background: Iterable[Coroutine[object, object, None]],
    service: Coroutine[object, object, None],
) -> None:
    """Run the background jobs until the service ends. A failure in any of them stops the rest."""
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(job) for job in background]
        await service
        for task in tasks:
            task.cancel()


async def _tick_idle_rooms(inbox: RoomInbox) -> None:
    """Let rooms check their deadlines, after the events already queued for them."""
    while True:
        await asyncio.sleep(_TICK_INTERVAL_SECONDS)
        inbox.tick()


async def _watch_plan(
    path: Path, active: Config, scenes: dict[str, Scene | HueScene], engine: Engine, log: JsonLog
) -> None:
    last_source = None
    last_error = None
    while True:
        await asyncio.sleep(_CONFIG_POLL_SECONDS)
        try:
            source = await asyncio.to_thread(path.read_text, encoding="utf-8-sig")
            if source == last_source:
                continue
            last_source = source
            candidate = parse_config(source)
            if not active.can_reload_plan_from(candidate):
                raise ValueError(
                    "Live reload supports scenes and schedules; restart for setup changes"
                )
        except (OSError, ValueError, yaml.YAMLError) as exc:
            if isinstance(exc, OSError):
                last_source = None
            if str(exc) != last_error:
                last_error = str(exc)
                log.record("config_reload_rejected", "", path=str(path), error=last_error)
            continue
        last_error = None
        if candidate == active:
            continue
        changed = {
            name
            for name in scenes.keys() | candidate.scenes.keys()
            if scenes.get(name) != candidate.scenes.get(name)
        }
        # Commit without an await so events see the updated policies and catalog together.
        engine.update_policies(candidate.policies(), changed_scenes=changed)
        scenes.clear()
        scenes.update(candidate.scenes)
        active = candidate
        log.record("config_reloaded", "", path=str(path))
