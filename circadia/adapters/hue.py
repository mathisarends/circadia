import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx
from hueify import Hueify
from hueify.color import kelvin_to_mirek
from hueify.errors import HueifyError
from hueify.models import LightEvent, ResourceType

from circadia.application import LightUnavailable
from circadia.config import Config
from circadia.domain import ApplyScene, LightCommand, ManualLightChangeEvent, TurnOff

_ECHO_WINDOW_SECONDS = 3


class HueLights:
    def __init__(self, hue: Hueify, config: Config) -> None:
        self._hue = hue
        self._config = config
        self._rooms_by_light = {str(room.light): name for name, room in config.rooms.items()}
        self._expected_updates: dict[str, _ExpectedLightUpdate] = {}

    def listen(self, handle: Callable[[str, ManualLightChangeEvent], Awaitable[None]]) -> None:
        async def changed(event: LightEvent) -> None:
            room = self._rooms_by_light.get(str(event.id))
            if room is None or all(
                v is None for v in (event.is_on, event.brightness, event.mirek, event.xy)
            ):
                return
            echo = self._expected_updates.get(room)
            if echo is not None and echo.matches(event):
                return
            self._expected_updates.pop(room, None)
            await handle(room, ManualLightChangeEvent(event.is_on))

        self._hue.on(ResourceType.LIGHT, changed)

    async def apply(self, room: str, command: LightCommand) -> None:
        if not self._hue.events.connected:
            raise LightUnavailable("Hue event stream disconnected")
        light = self._config.rooms[room].light
        echo_until = time.monotonic() + _ECHO_WINDOW_SECONDS
        try:
            match command:
                case ApplyScene(scene=scene_name):
                    scene = self._config.scenes[scene_name]
                    self._expected_updates[room] = _ExpectedLightUpdate(
                        on=True,
                        until=echo_until,
                        brightness=scene.brightness,
                        mirek=kelvin_to_mirek(scene.kelvin),
                    )
                    response = await self._hue.lights.turn_on(
                        light, brightness=scene.brightness, kelvin=scene.kelvin, transition=0
                    )
                case TurnOff():
                    self._expected_updates[room] = _ExpectedLightUpdate(on=False, until=echo_until)
                    response = await self._hue.lights.turn_off(light, transition=0)
            if response.errors:
                raise LightUnavailable(str(response.errors))
        except (HueifyError, httpx.HTTPError, OSError, ValueError, LightUnavailable) as exc:
            self._expected_updates.pop(room, None)
            raise LightUnavailable(str(exc)) from exc


@dataclass(frozen=True)
class _ExpectedLightUpdate:
    on: bool
    until: float
    brightness: float | None = None
    mirek: int | None = None

    def matches(self, event: LightEvent) -> bool:
        if time.monotonic() > self.until or event.xy is not None:
            return False
        if event.is_on is not None and event.is_on != self.on:
            return False
        if event.brightness is not None and (
            self.brightness is None or abs(event.brightness - self.brightness) > 0.6
        ):
            return False
        return event.mirek is None or (
            self.mirek is not None and abs(event.mirek - self.mirek) <= 1
        )
