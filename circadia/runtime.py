"""Wire the long-running service and own its resources."""

import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from hueify import Hueify
from pydantic import ValidationError

from circadia.adapters.common import JsonLog, SystemClock
from circadia.adapters.hue import HueLights
from circadia.adapters.mqtt import MqttGateway
from circadia.application import Engine, Lights
from circadia.config import Config, HueScene, HueSettings, MqttSettings, Scene, parse_config
from circadia.simulation import DryRunLights
from circadia.wiring import assemble

_CONFIG_POLL_SECONDS = 1


async def serve(
    config: Config, simulate_lights: bool = False, *, config_path: Path | None = None
) -> None:
    clock = SystemClock(ZoneInfo(config.timezone))
    log = JsonLog(clock)
    scenes = dict(config.scenes)
    # Hue and the MQTT router share the catalog for this running service.
    live = config.model_copy(update={"scenes": scenes})
    gateway = MqttGateway(live, clock, log)
    async with AsyncExitStack() as stack:
        lights: Lights = DryRunLights()
        hue = None
        if not simulate_lights:
            hue = await stack.enter_async_context(_hue_bridge())
            lights = HueLights(hue, live)
        container = stack.enter_context(
            assemble(config=config, clock=clock, lights=lights, publisher=gateway, journal=log)
        )
        settings = container.get(MqttSettings)
        engine = container.get(Engine)
        if isinstance(lights, HueLights) and hue is not None:
            lights.listen(engine.handle)
            await hue.start_stream()
        async with asyncio.TaskGroup() as tasks:
            watcher = None
            if config_path is not None:
                watcher = tasks.create_task(_watch_plan(config_path, config, scenes, engine, log))
            await gateway.run(engine, settings)
            if watcher is not None:
                watcher.cancel()


def _hue_bridge() -> Hueify:
    try:
        settings = HueSettings()
        return Hueify(bridge_ip=settings.bridge_ip, app_key=settings.app_key.get_secret_value())
    except ValidationError:
        raise ValueError("Check HUE_BRIDGE_IP and HUE_APP_KEY in the environment") from None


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
