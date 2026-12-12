"""Wire the long-running service and own its resources."""

import asyncio
from collections.abc import Coroutine, Iterable
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from circadia.adapters.clock import SystemClock
from circadia.adapters.diagnostics import inventory, read_room
from circadia.adapters.hue import connect_hue
from circadia.adapters.journal import JsonLog
from circadia.adapters.mqtt import MqttGateway
from circadia.adapters.zigbee import follow_zigbee, mqtt_transport
from circadia.application import Engine, RoomInbox
from circadia.config import Config, HueSettings, MqttSettings, parse_config
from circadia.learning import start_learning
from circadia.simulation import DryRunLights
from circadia.wiring import assemble

_CONFIG_POLL_SECONDS = 1


async def discover(*, include_hue: bool) -> dict[str, object]:
    return await inventory(MqttSettings(), HueSettings() if include_hue else None)


async def explain(config: Config, room: str) -> dict[str, object]:
    state = await read_room(room, MqttSettings())
    policy = config.policies()[room]
    local = datetime.now(ZoneInfo(config.timezone))
    names = {device.ieee: name for name, device in config.devices.items()}
    active = [names.get(key, key) for key in state.get("active_sensors", [])]
    upcoming = []
    for day in (local.date(), local.date() + timedelta(days=1)):
        for start, scene in policy.schedule_on(day):
            change = datetime.combine(day, start, tzinfo=local.tzinfo)
            if change > local and scene != policy.scene_at(local):
                upcoming.append({"at": change.isoformat(), "scene": scene})
    source = state.get("ambient_sensor")
    lights = {str(identifier): alias for alias, identifier in config.lights.items()}
    return {
        "room": room,
        "active": active,
        "scheduled_scene": policy.scene_at(local),
        "next_schedule_change": upcoming[0] if upcoming else None,
        "daylight_source": names.get(source, source),
        "missing_sensors": sorted(
            names.get(k, k) for k in policy.sensors.difference(state.get("online", []))
        ),
        "threshold_lux": policy.daylight,
        **state,
        "manual_lights": {
            lights.get(key, key): detail for key, detail in state.get("manual_lights", {}).items()
        },
        "lamp_rules": {
            lights.get(key, key): detail for key, detail in state.get("lamp_rules", {}).items()
        },
        "unreachable_lights": [lights.get(key, key) for key in state.get("unreachable_lights", [])],
    }


async def serve(
    config: Config,
    simulate_lights: bool = False,
    *,
    config_path: Path | None = None,
    learn: list[str] | None = None,
    history_dir: Path = Path("local/learning"),
) -> None:
    if learn and simulate_lights:
        raise ValueError("Simulated lights cannot supply live calibration observations")
    if learn and set(learn) - config.rooms.keys():
        raise ValueError("Unknown room for --learn")
    clock = SystemClock(ZoneInfo(config.timezone))
    log = JsonLog(clock)
    # Hue and the MQTT router share the catalog for this running service.
    live = config.model_copy(update={"scenes": dict(config.scenes), "rooms": dict(config.rooms)})
    gateway = MqttGateway(live, clock, log)
    source = nullcontext(DryRunLights()) if simulate_lights else connect_hue(live, clock)
    async with source as lights:
        with assemble(
            config=config, clock=clock, lights=lights, publisher=gateway, journal=log
        ) as container:
            settings = container.get(MqttSettings)
            engine = container.get(Engine)
            if learn:
                await start_learning(engine, config, learn, history_dir, log)
            inbox = RoomInbox(engine)
            await lights.start(inbox.put)
            zigbee = follow_zigbee(config, mqtt_transport(settings), inbox.put, inbox.tick, log)
            background = [inbox.run(), zigbee]
            if config_path is not None:
                background.append(_watch_plan(config_path, config, live, engine, log))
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


async def _watch_plan(
    path: Path, active: Config, live: Config, engine: Engine, log: JsonLog
) -> None:
    scenes = live.scenes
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
                raise ValueError("Restart to change the timezone, room hardware or sensor bindings")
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
        live.rooms.update(candidate.rooms)
        active = candidate
        log.record("config_reloaded", "", path=str(path))
