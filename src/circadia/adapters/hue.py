import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx
from hueify import Hueify
from hueify.color import kelvin_to_mirek
from hueify.errors import HueifyError
from hueify.models import LightEvent, ResourceType

from circadia.application import LightUnavailable
from circadia.config import Config, Scene
from circadia.domain import Command, Manual


@dataclass(frozen=True)
class Expected:
    scene: Scene | None
    until: float

    def matches(self, event: LightEvent) -> bool:
        if time.monotonic() > self.until or event.xy is not None:
            return False
        if event.is_on is not None and event.is_on != (self.scene is not None):
            return False
        if self.scene is None:
            return event.brightness is None and event.mirek is None
        return (
            event.brightness is None or abs(event.brightness - self.scene.brightness) <= 0.6
        ) and (event.mirek is None or abs(event.mirek - kelvin_to_mirek(self.scene.kelvin)) <= 1)


class HueLights:
    def __init__(self, hue: Hueify, config: Config) -> None:
        self.hue = hue
        self.config = config
        self.rooms = {str(r.light): name for name, r in config.rooms.items()}
        self.expected: dict[str, Expected] = {}

    def listen(self, handle: Callable[[str, Manual], Awaitable[None]]) -> None:
        async def changed(event: LightEvent) -> None:
            room = self.rooms.get(str(event.id))
            if not room or all(
                v is None for v in (event.is_on, event.brightness, event.mirek, event.xy)
            ):
                return
            echo = self.expected.get(room)
            if echo and echo.matches(event):
                return
            self.expected.pop(room, None)
            await handle(room, Manual(event.is_on))

        self.hue.on(ResourceType.LIGHT, changed)

    async def apply(self, room: str, command: Command) -> None:
        if not self.hue.events.connected:
            raise LightUnavailable("Hue event stream disconnected")
        light = self.config.rooms[room].light
        scene = self.config.scenes[command.scene] if command.scene is not None else None
        self.expected[room] = Expected(scene, time.monotonic() + 3)
        try:
            if scene:
                response = await self.hue.lights.turn_on(
                    light, brightness=scene.brightness, kelvin=scene.kelvin, transition=0
                )
            else:
                response = await self.hue.lights.turn_off(light, transition=0)
            if response.errors:
                raise LightUnavailable(str(response.errors))
        except (HueifyError, httpx.HTTPError, OSError, ValueError, LightUnavailable) as exc:
            self.expected.pop(room, None)
            raise LightUnavailable(str(exc)) from exc
