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

_ECHO_WINDOW_SECONDS = 3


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
        self._hue = hue
        self._config = config
        self._rooms_by_light = {str(room.light): name for name, room in config.rooms.items()}
        self._expected: dict[str, Expected] = {}

    def listen(self, handle: Callable[[str, Manual], Awaitable[None]]) -> None:
        async def changed(event: LightEvent) -> None:
            room = self._rooms_by_light.get(str(event.id))
            if room is None or all(
                v is None for v in (event.is_on, event.brightness, event.mirek, event.xy)
            ):
                return
            echo = self._expected.get(room)
            if echo is not None and echo.matches(event):
                return
            self._expected.pop(room, None)
            await handle(room, Manual(event.is_on))

        self._hue.on(ResourceType.LIGHT, changed)

    async def apply(self, room: str, command: Command) -> None:
        if not self._hue.events.connected:
            raise LightUnavailable("Hue event stream disconnected")
        light = self._config.rooms[room].light
        scene = self._config.scenes[command.scene] if command.scene is not None else None
        self._expected[room] = Expected(scene, time.monotonic() + _ECHO_WINDOW_SECONDS)
        try:
            if scene is not None:
                response = await self._hue.lights.turn_on(
                    light, brightness=scene.brightness, kelvin=scene.kelvin, transition=0
                )
            else:
                response = await self._hue.lights.turn_off(light, transition=0)
            if response.errors:
                raise LightUnavailable(str(response.errors))
        except (HueifyError, httpx.HTTPError, OSError, ValueError, LightUnavailable) as exc:
            self._expected.pop(room, None)
            raise LightUnavailable(str(exc)) from exc
