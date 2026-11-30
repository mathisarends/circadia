from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

import httpx
from hueify import Hueify
from hueify.color import kelvin_to_mirek
from hueify.errors import HueifyError
from hueify.models import (
    ColorTemperatureState,
    DimmingState,
    HueApiResponse,
    LightEvent,
    LightUpdate,
    OnState,
    ResourceIdentifier,
    ResourceType,
)
from pydantic import ValidationError

from circadia.application import Clock, LightUnavailable
from circadia.config import Config, HueScene, HueSettings, Scene
from circadia.domain import ApplyScene, LightCommand, ManualLightChangeEvent, TurnOff

_ECHO_WINDOW_SECONDS = 3
_COLOR_TOLERANCE = 0.002


class HueLights:
    def __init__(self, hue: Hueify, config: Config, clock: Clock) -> None:
        self._hue = hue
        self._config = config
        self._clock = clock
        self._rooms_by_light: dict[UUID, str] = {}
        for name, room in config.rooms.items():
            self._rooms_by_light.update(dict.fromkeys(room.light_ids, name))
        self._expected_updates: dict[UUID, _ExpectedLightUpdate] = {}
        self._light_on: dict[UUID, bool] = {}

    async def start(self, handle: Callable[[str, ManualLightChangeEvent], Awaitable[None]]) -> None:
        """Report manual changes to `handle` for as long as the bridge is connected."""

        async def changed(event: LightEvent) -> None:
            room = self._rooms_by_light.get(event.id)
            if room is None or not _has_light_change(event):
                return
            if event.is_on is not None:
                self._light_on[event.id] = event.is_on
            echo = self._expected_updates.get(event.id)
            if echo is not None and echo.matches(event, self._clock.elapsed()):
                return
            self._expected_updates.pop(event.id, None)
            on = None if event.is_on is None else self._room_is_on(room)
            await handle(room, ManualLightChangeEvent(on))

        self._hue.on(ResourceType.LIGHT, changed)
        await self._hue.start_stream()

    async def apply(self, room: str, command: LightCommand) -> bool | None:
        if not self._hue.events.connected:
            raise LightUnavailable("Hue event stream disconnected")
        lights = self._config.rooms[room].light_ids
        try:
            match command:
                case ApplyScene(scene=scene_name):
                    scene = self._config.scenes.get(scene_name)
                    if scene is None:
                        raise LightUnavailable(f"Scene {scene_name} is no longer configured")
                    if isinstance(scene, HueScene):
                        await self._apply_hue_scene(scene.hue_scene_id, lights)
                    else:
                        for light in lights:
                            await self._apply_light(light, scene)
                case TurnOff():
                    for light in lights:
                        await self._apply_light(light, None)
        except (HueifyError, httpx.HTTPError, OSError, ValueError) as exc:
            raise LightUnavailable(str(exc)) from exc
        return self._room_is_on(room)

    def _room_is_on(self, room: str) -> bool | None:
        states = {self._light_on.get(light) for light in self._config.rooms[room].light_ids}
        if True in states:
            return True
        return None if None in states else False

    async def _apply_hue_scene(self, scene_id: UUID, lights: tuple[UUID, ...]) -> None:
        scene = await self._hue.scenes.get_one(scene_id)
        targets = {entry.target.rid: entry.action for entry in scene.actions}
        if (
            not targets
            or not targets.keys() <= set(lights)
            or any(entry.target.rtype != ResourceType.LIGHT for entry in scene.actions)
        ):
            raise LightUnavailable(f"Hue scene {scene_id} must target lights assigned to this room")
        await self._write(targets, self._hue.scenes.activate(scene_id, transition=0))

    async def _apply_light(self, light: UUID, scene: Scene | None) -> None:
        desired = LightUpdate(on=OnState(on=scene is not None))
        if scene is not None:
            desired.dimming = DimmingState(brightness=scene.brightness)
            desired.color_temperature = ColorTemperatureState(mirek=kelvin_to_mirek(scene.kelvin))
        if scene is None:
            write = self._hue.lights.turn_off(light, transition=0)
        else:
            write = self._hue.lights.turn_on(
                light, brightness=scene.brightness, kelvin=scene.kelvin, transition=0
            )
        await self._write({light: desired}, write)

    async def _write(
        self, targets: dict[UUID, LightUpdate], write: Awaitable[HueApiResponse[ResourceIdentifier]]
    ) -> None:
        until = self._clock.elapsed() + _ECHO_WINDOW_SECONDS
        updates = {
            light: _ExpectedLightUpdate(desired, until) for light, desired in targets.items()
        }
        self._expected_updates.update(updates)
        try:
            response = await write
            if response.errors:
                raise LightUnavailable(str(response.errors))
        except BaseException:
            for light, expected in updates.items():
                if self._expected_updates.get(light) is expected:
                    del self._expected_updates[light]
            raise
        for light, expected in updates.items():
            on = expected.desired.is_on
            if on is not None and self._expected_updates.get(light) is expected:
                self._light_on[light] = on


@asynccontextmanager
async def connect_hue(config: Config, clock: Clock) -> AsyncGenerator[HueLights]:
    try:
        settings = HueSettings()
        bridge = Hueify(bridge_ip=settings.bridge_ip, app_key=settings.app_key.get_secret_value())
    except ValidationError:
        raise ValueError("Check HUE_BRIDGE_IP and HUE_APP_KEY in the environment") from None
    async with bridge:
        yield HueLights(bridge, config, clock)


@dataclass(frozen=True)
class _ExpectedLightUpdate:
    desired: LightUpdate
    until: float

    def matches(self, event: LightEvent, now: float) -> bool:
        if now > self.until:
            return False
        if event.is_on is not None and event.is_on != self.desired.is_on:
            return False
        if event.brightness is not None and (
            self.desired.brightness is None or abs(event.brightness - self.desired.brightness) > 0.6
        ):
            return False
        if event.mirek is not None and (
            self.desired.mirek is None or abs(event.mirek - self.desired.mirek) > 1
        ):
            return False
        if event.xy is not None and (
            self.desired.xy is None
            or abs(event.xy.x - self.desired.xy.x) > _COLOR_TOLERANCE
            or abs(event.xy.y - self.desired.xy.y) > _COLOR_TOLERANCE
        ):
            return False
        return all(
            value is None or value == expected
            for value, expected in zip(
                _extra_light_state(event), _extra_light_state(self.desired), strict=True
            )
        )


def _has_light_change(update: LightUpdate) -> bool:
    return any(
        value is not None
        for value in (
            update.is_on,
            update.brightness,
            update.mirek,
            update.xy,
            *_extra_light_state(update),
        )
    )


def _extra_light_state(update: LightUpdate) -> tuple[object, ...]:
    return (update.gradient, update.effects, update.timed_effects)
