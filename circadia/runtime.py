"""Wire the long-running service and own its resources."""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine, Iterable
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from circadia.adapters.clock import SystemClock
from circadia.adapters.diagnostics import inventory, read_room
from circadia.adapters.hue import connect_hue
from circadia.adapters.journal import JsonLog
from circadia.adapters.mqtt import MqttGateway
from circadia.adapters.zigbee import ZigbeeLink, mqtt_transport
from circadia.application import Engine, RoomInbox
from circadia.config import Config, HueSettings, MqttSettings, parse, read_text
from circadia.learning import start_learning
from circadia.simulation import DryRunLights
from circadia.wiring import assemble

_CONFIG_POLL_SECONDS = 1


async def discover(*, include_hue: bool) -> dict[str, object]:
    return await inventory(MqttSettings(), HueSettings() if include_hue else None)


async def explain(config: Config, room: str) -> dict[str, object]:
    state = await read_room(room, MqttSettings())
    policy = config.rooms[room].policy
    local = datetime.now(ZoneInfo(config.timezone))
    names = {sensor.zigbee: key for key, sensor in config.rooms[room].settings.sensors.items()}
    active = [names.get(key, key) for key in state.get("active_sensors", [])]
    upcoming = []
    for day in (local.date(), local.date() + timedelta(days=1)):
        for start, scene in policy.schedule_on(day):
            change = datetime.combine(day, start, tzinfo=local.tzinfo)
            if change > local and scene != policy.scene_at(local):
                upcoming.append({"at": change.isoformat(), "scene": scene})
    source = state.get("ambient_sensor")
    lights = config.lamp_names(room)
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
    path: Path | None = None,
    learn: list[str] | None = None,
    history_dir: Path = Path("local/learning"),
) -> None:
    """Run until cancelled. With the path of the YAML file, adopt every valid change."""
    if learn and simulate_lights:
        raise ValueError("Simulated lights cannot supply live calibration observations")
    if learn and set(learn) - config.rooms.keys():
        raise ValueError("Unknown room for --learn")
    clock = SystemClock(ZoneInfo(config.timezone))
    log = JsonLog(clock)
    gateway = MqttGateway(config, clock, log)
    source = nullcontext(DryRunLights()) if simulate_lights else connect_hue(config, clock)
    async with source as lights:
        with assemble(
            config=config, clock=clock, lights=lights, publisher=gateway, journal=log
        ) as container:
            settings = container.get(MqttSettings)
            engine = container.get(Engine)
            if learn:
                await start_learning(engine, config, learn, history_dir, log)
            inbox = RoomInbox(engine)
            zigbee = ZigbeeLink(config, inbox.put, log)

            async def adopt(active: Config, candidate: Config) -> None:
                # Without an await in between, no event sees parts of both configurations.
                engine.update_policies(
                    candidate.policies(), changed_scenes=_changed_scenes(active, candidate)
                )
                inbox.follow_rooms()
                lights.rebind(candidate)
                zigbee.rebind(candidate)
                await gateway.rebind(candidate)
                changed = [
                    name for name in learn or () if _has_new_hardware(active, candidate, name)
                ]
                try:
                    await start_learning(engine, candidate, changed, history_dir, log)
                except (ValueError, OSError) as exc:
                    log.record("learning_error", "", error=str(exc))

            background = [
                inbox.run(),
                zigbee.run(mqtt_transport(settings), inbox.tick),
                lights.follow(inbox.put),
            ]
            if path is not None:
                background.append(_follow_file(path, config, adopt, log))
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
                log.record("config_reload_rejected", "", path=str(path), error=last_error)
            continue
        last_error = None
        if candidate.same_as(active):
            continue
        await adopt(active, candidate)
        active = candidate
        log.record("config_reloaded", "", path=str(path))


def _has_new_hardware(active: Config, candidate: Config, room: str) -> bool:
    """Visits only compare well as long as the lamps and sensors stay the same."""
    if room not in candidate.rooms:
        return False
    if room not in active.rooms:
        return True
    old, new = active.rooms[room].settings, candidate.rooms[room].settings
    return (old.lamps, old.sensors) != (new.lamps, new.sensors)


def _changed_scenes(active: Config, candidate: Config) -> dict[str, set[str]]:
    changed = {}
    for room in active.rooms.keys() & candidate.rooms.keys():
        before, after = active.rooms[room].scenes, candidate.rooms[room].scenes
        changed[room] = {
            name for name in before.keys() | after.keys() if before.get(name) != after.get(name)
        }
    return changed
