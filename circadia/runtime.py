"""Wire the long-running service and own its resources."""

from contextlib import AsyncExitStack
from zoneinfo import ZoneInfo

from hueify import Hueify
from pydantic import ValidationError

from circadia.adapters.common import JsonLog, SystemClock
from circadia.adapters.hue import HueLights
from circadia.adapters.mqtt import MqttGateway
from circadia.application import Engine, Lights
from circadia.config import Config, HueSettings, MqttSettings
from circadia.domain import LightCommand
from circadia.wiring import assemble


class DryRunLights:
    async def apply(self, room: str, command: LightCommand) -> None:
        """The application journal records the simulated command."""


async def serve(config: Config, simulate_lights: bool = False) -> None:
    log = JsonLog()
    clock = SystemClock(ZoneInfo(config.timezone))
    gateway = MqttGateway(config, clock, log)
    async with AsyncExitStack() as stack:
        lights: Lights = DryRunLights()
        hue = None
        if not simulate_lights:
            try:
                hue_settings = HueSettings()
                bridge = Hueify(
                    bridge_ip=hue_settings.bridge_ip,
                    app_key=hue_settings.app_key.get_secret_value(),
                )
            except ValidationError:
                raise ValueError("Check HUE_BRIDGE_IP and HUE_APP_KEY in the environment") from None
            hue = await stack.enter_async_context(bridge)
            lights = HueLights(hue, config)
        container = stack.enter_context(
            assemble(config=config, clock=clock, lights=lights, publisher=gateway, journal=log)
        )
        settings = container.get(MqttSettings)
        engine = container.get(Engine)
        if isinstance(lights, HueLights) and hue is not None:
            lights.listen(engine.handle)
            await hue.start_stream()
        await gateway.run(engine, settings)
