from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

import httpx2
from hueify import Hueify
from hueify.color import hex_to_rgb, kelvin_to_mirek, rgb_to_xy
from hueify.errors import HueifyError
from hueify.models import (
    ColorState,
    ColorTemperatureState,
    DimmingState,
    DynamicsState,
    HueApiResponse,
    LightEvent,
    LightUpdate,
    OnState,
    ResourceIdentifier,
    ResourceType,
)
from pydantic import ValidationError

from circadia.adapters.reachability import Reachability
from circadia.application import Clock, LightUnavailable
from circadia.config import Config, HueScene, HueSettings, Lamp, Scene, Unlit
from circadia.domain import (
    LightAvailabilityEvent,
    LightCommand,
    ManualLightChangeEvent,
    RestoreManual,
    TurnOff,
)

_ECHO_WINDOW_SECONDS = 3
_COLOR_TOLERANCE = 0.002


class HueLights:
    def __init__(self, hue: Hueify, config: Config, clock: Clock) -> None:
        self._hue = hue
        self._config = config
        self._clock = clock
        self._rooms_by_light: dict[UUID, str] = {}
        for name in config.rooms:
            self._rooms_by_light.update(dict.fromkeys(config.lights_for(name), name))
        self._expected_updates: dict[UUID, _ExpectedLightUpdate] = {}
        self._reachability = Reachability(hue, clock, self._rooms_by_light)

    async def start(
        self, report: Callable[[str, ManualLightChangeEvent | LightAvailabilityEvent], None]
    ) -> None:
        """Observe external adjustments and light connectivity independently."""

        async def changed(event: LightEvent) -> None:
            room = self._rooms_by_light.get(event.id)
            if room is None or not _has_light_change(event):
                return
            if self._reachability.restarting(event.id):
                return
            self._reachability.remember(event.id, event)
            echo = self._expected_updates.get(event.id)
            if echo is not None and echo.matches(event, self._clock.elapsed()):
                return
            self._expected_updates.pop(event.id, None)
            on = self._reachability.room_is_on(room)
            if on is False and event.is_on is None:
                # Final brightness feedback after power-off is not a new choice.
                return
            report(room, ManualLightChangeEvent(on))

        self._hue.on(ResourceType.LIGHT, changed)
        self._reachability.watch(report)
        await self._hue.start_stream()

    async def apply(self, room: str, command: LightCommand) -> bool | None:
        if not self._hue.events.connected:
            raise LightUnavailable("Hue event stream disconnected")
        lights = self._config.lights_for(room)
        available = tuple(light for light in lights if self._reachability.available(light))
        if not available:
            raise LightUnavailable("No reachable lights in the room")
        seconds = command.transition_seconds
        try:
            if isinstance(command, TurnOff):
                await self._apply_lamps(dict.fromkeys(available), seconds)
            elif isinstance(command, RestoreManual):
                restored = {}
                for light in available:
                    if str(light) in command.lights:
                        desired = self._reachability.restore(light, seconds)
                        if desired is not None:
                            restored[light] = desired
                await self._apply_lamps(restored, seconds)
            else:
                scene = self._config.scenes.get(command.scene)
                if scene is None:
                    raise LightUnavailable(f"Scene {command.scene} is no longer configured")
                if isinstance(scene, HueScene):
                    await self._apply_hue_scene(scene.hue_scene_id, lights, seconds)
                elif isinstance(scene, dict):
                    if not self._config.supports_scene(room, command.scene):
                        raise LightUnavailable(f"Scene {command.scene} must target this room")
                    targets = {
                        self._config.lights[key]: value
                        for key, value in scene.items()
                        if self._config.lights[key] in available
                    }
                    await self._apply_lamps(targets, seconds)
                else:
                    await self._apply_lamps(dict.fromkeys(available, scene), seconds)
        except (HueifyError, httpx2.HTTPError, OSError, ValueError) as exc:
            raise LightUnavailable(str(exc)) from exc
        return self._reachability.room_is_on(room)

    async def _apply_hue_scene(
        self, scene_id: UUID, lights: tuple[UUID, ...], seconds: float
    ) -> None:
        scene = await self._hue.scenes.get_one(scene_id)
        targets = {entry.target.rid: entry.action for entry in scene.actions}
        if (
            not targets
            or not targets.keys() <= set(lights)
            or any(entry.target.rtype != ResourceType.LIGHT for entry in scene.actions)
        ):
            raise LightUnavailable(f"Hue scene {scene_id} must target lights assigned to this room")
        await self._write(targets, self._hue.scenes.activate(scene_id, transition=seconds), seconds)

    async def _apply_lamps(
        self, targets: Mapping[UUID, Lamp | Unlit | Scene | LightUpdate | None], seconds: float
    ) -> None:
        # Wait for the whole batch even on partial failure so a late lamp cannot
        # overwrite the next command in the room queue.
        writes = []
        for light, spec in targets.items():
            desired = spec if isinstance(spec, LightUpdate) else _update(spec, seconds)
            writes.append(
                self._write({light: desired}, self._hue.lights.apply(light, desired), seconds)
            )
        results = await asyncio.gather(*writes, return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException):
                raise result

    async def _write(
        self,
        targets: dict[UUID, LightUpdate],
        write: Awaitable[HueApiResponse[ResourceIdentifier]],
        seconds: float,
    ) -> None:
        until = self._clock.elapsed() + seconds + _ECHO_WINDOW_SECONDS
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
            if self._expected_updates.get(light) is expected and self._reachability.available(
                light
            ):
                self._reachability.remember(light, expected.desired)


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


def _update(scene: Scene | Lamp | Unlit | None, seconds: float) -> LightUpdate:
    dynamics = DynamicsState(duration=round(seconds * 1000))
    if scene is None or isinstance(scene, Unlit):
        return LightUpdate(on=OnState(on=False), dynamics=dynamics)
    desired = LightUpdate(
        on=OnState(on=True), dimming=DimmingState(brightness=scene.brightness), dynamics=dynamics
    )
    if scene.kelvin is not None:
        desired.color_temperature = ColorTemperatureState(mirek=kelvin_to_mirek(scene.kelvin))
    if isinstance(scene, Lamp) and scene.color:
        desired.color = ColorState(xy=rgb_to_xy(hex_to_rgb(scene.color)))
    return desired


def _has_light_change(update: LightEvent) -> bool:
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


def _extra_light_state(update: LightUpdate | LightEvent) -> tuple[object, ...]:
    return (update.gradient, update.effects, update.timed_effects)
