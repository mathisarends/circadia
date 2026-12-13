from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from uuid import UUID

import httpx2
from hueify import (
    Color,
    EventOverflowError,
    Hue,
    HueEvent,
    HueifyError,
    LightEvent,
    StreamAuthenticationError,
)
from hueify.clip.models import (
    ColorState,
    ColorTemperatureState,
    DimmingState,
    DynamicsState,
    LightUpdate,
    OnState,
    ResourceType,
    ZigbeeConnectivityEvent,
)
from pydantic import ValidationError

from circadia.adapters.feedback import ExpectedUpdate, changed_properties
from circadia.adapters.reachability import Reachability
from circadia.application import Clock, LightUnavailable
from circadia.config import Config, HueScene, HueSettings, Lamp, Scene, Unlit
from circadia.controls import Levels
from circadia.domain import (
    ApplyScene,
    LightAvailabilityEvent,
    LightCommand,
    ManualLightChangeEvent,
    RestoreManual,
    TurnOff,
)

_LOG = logging.getLogger(__name__)
_INITIAL_RETRY_SECONDS = 1
_MAX_RETRY_SECONDS = 30
type _Report = Callable[[str, ManualLightChangeEvent | LightAvailabilityEvent], None]


class HueLights:
    def __init__(self, hue: Hue, config: Config, clock: Clock) -> None:
        self._hue = hue
        self._config = config
        self._clock = clock
        self._rooms_by_light: dict[UUID, str] = {}
        for name in config.rooms:
            self._rooms_by_light.update(dict.fromkeys(config.lights_for(name), name))
        self._expected_updates: dict[UUID, ExpectedUpdate] = {}
        self._reachability = Reachability(hue, clock, self._rooms_by_light)

    async def follow(self, report: _Report) -> None:
        """Report external adjustments and light connectivity until cancelled."""
        async with asyncio.TaskGroup() as tasks:
            observer: asyncio.Task[None] | None = None
            async for status in self._hue.events.watch_connection():
                if observer is not None:
                    if status.connected:
                        continue
                    # An outage loses events. The next observer subscribes while the
                    # stream is down and reads the current state once it is back.
                    observer.cancel()
                    await asyncio.wait([observer])
                observer = tasks.create_task(self._observe(report))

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
                await self._apply_lamps(dict.fromkeys(available, _update(None, seconds)), seconds)
            elif isinstance(command, RestoreManual):
                await self._apply_lamps(self._restore(available, command.lights, seconds), seconds)
            else:
                await self._apply_scene(room, command, available)
        except (HueifyError, httpx2.HTTPError, OSError, ValueError) as exc:
            raise LightUnavailable(str(exc)) from exc
        return self._reachability.room_is_on(room)

    async def _observe(self, report: _Report) -> None:
        retry_seconds = _INITIAL_RETRY_SECONDS
        while True:
            try:
                # A lamp's startup reports only make sense after its connectivity change,
                # so one watch keeps both resource types in order.
                async with self._hue.watch() as changes:
                    await self._reachability.refresh(report, self._expected_updates)
                    async for event in changes:
                        self._handle(event, report)
                return
            except EventOverflowError:
                _LOG.warning("Fell behind the Hue events. Reading the current state again.")
            except StreamAuthenticationError:
                # hueify logs the rejected key and gives up. A new watch tries again.
                await asyncio.sleep(retry_seconds)
                retry_seconds = min(_MAX_RETRY_SECONDS, retry_seconds * 2)

    def _handle(self, event: HueEvent, report: _Report) -> None:
        match event:
            case LightEvent():
                self._light_changed(event, report)
            case ZigbeeConnectivityEvent():
                self._reachability.update(event, report)

    def _light_changed(self, event: LightEvent, report: _Report) -> None:
        room = self._rooms_by_light.get(event.id)
        properties = changed_properties(event)
        if room is None or not properties:
            return
        if self._reachability.restarting(event.id):
            return
        echo = self._expected_updates.get(event.id)
        if echo is not None and echo.matches(event, self._clock.elapsed()):
            return
        self._reachability.remember(event.id, event)
        self._expected_updates.pop(event.id, None)
        on = self._reachability.room_is_on(room)
        if on is False and event.is_on is None:
            # Final brightness feedback after power-off is not a new choice.
            return
        report(room, ManualLightChangeEvent(on, str(event.id), properties))

    def _restore(
        self, available: tuple[UUID, ...], lights: frozenset[str], seconds: float
    ) -> dict[UUID, LightUpdate]:
        targets = {}
        for light in available:
            if str(light) in lights:
                desired = self._reachability.restore(light, seconds)
                if desired is not None:
                    targets[light] = desired
        return targets

    async def _apply_scene(
        self, room: str, command: ApplyScene, available: tuple[UUID, ...]
    ) -> None:
        scene = self._config.scenes.get(command.scene)
        if scene is None:
            raise LightUnavailable(f"Scene {command.scene} is no longer configured")
        seconds = command.transition_seconds
        eligible = {key for key in available if str(key) not in command.protected}
        if command.only:
            eligible = {key for key in eligible if str(key) in command.only}
        targets = self._restore(available, command.restore, seconds)
        for choice in command.zones:
            key = UUID(choice.light)
            if key in eligible:
                targets[key] = self._zone_target(choice.scene, key, seconds)
                eligible.remove(key)
        if not eligible:
            await self._apply_lamps(targets, seconds)
            return
        if isinstance(scene, HueScene):
            actions = await self._native_actions(scene.hue_scene_id, room)
            if actions.keys() <= eligible and not targets:
                native = self._hue.scenes.by_id(scene.hue_scene_id)
                await self._write(actions, native.activate(fade=seconds), seconds)
                return
            # A native recall cannot exclude protected lights. Send only the
            # eligible scene actions, with the same fade and echo tracking.
            for key, action in actions.items():
                if key in eligible:
                    action.dynamics = DynamicsState(duration=round(seconds * 1000))
                    targets[key] = action
        elif isinstance(scene, dict):
            if not self._config.supports_scene(room, command.scene):
                raise LightUnavailable(f"Scene {command.scene} must target this room")
            for name, value in scene.items():
                key = self._config.lights[name]
                if key in eligible:
                    targets[key] = self._lamp_target(key, value, command)
        else:
            for key in eligible:
                targets[key] = self._lamp_target(key, scene, command)
        await self._apply_lamps(targets, seconds)

    def _lamp_target(
        self, key: UUID, scene: Scene | Lamp | Unlit, command: ApplyScene
    ) -> LightUpdate:
        target = _update(scene, command.transition_seconds, command.levels)
        if command.levels:
            self._reachability.limit_levels(key, target)
        return target

    def _zone_target(self, name: str, light: UUID, seconds: float) -> LightUpdate:
        scene = self._config.scenes.get(name)
        if isinstance(scene, Scene):
            return _update(scene, seconds)
        if isinstance(scene, dict):
            for alias, spec in scene.items():
                if self._config.lights[alias] == light:
                    return _update(spec, seconds)
        raise LightUnavailable(f"Zone scene {name} has no setting for light {light}")

    async def _native_actions(self, scene_id: UUID, room: str) -> dict[UUID, LightUpdate]:
        scene = await self._hue.scenes.by_id(scene_id).read()
        targets = {entry.target.rid: entry.action for entry in scene.actions}
        if (
            not targets
            or not targets.keys() <= set(self._config.lights_for(room))
            or any(entry.target.rtype != ResourceType.LIGHT for entry in scene.actions)
        ):
            raise LightUnavailable(f"Hue scene {scene_id} must target lights assigned to this room")
        for zone in self._config.rooms[room].zones.values():
            if any(self._config.lights[name] not in targets for name in zone.lights):
                raise LightUnavailable(f"Hue scene {scene_id} must cover the room's zone lights")
        return targets

    async def _apply_lamps(self, targets: Mapping[UUID, LightUpdate], seconds: float) -> None:
        # Wait for the whole batch even on partial failure so a late lamp cannot
        # overwrite the next command in the room queue.
        writes = []
        for light, desired in targets.items():
            writes.append(self._write({light: desired}, self._send(light, desired), seconds))
        results = await asyncio.gather(*writes, return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException):
                raise result

    async def _send(self, light: UUID, desired: LightUpdate) -> None:
        response = await self._hue.clip.lights.update(light, desired)
        response.raise_for_errors()

    async def _write(
        self, targets: dict[UUID, LightUpdate], write: Awaitable[None], seconds: float
    ) -> None:
        sent = self._clock.elapsed()
        updates = {
            light: ExpectedUpdate(desired, self._reachability.restore(light, 0), sent, seconds)
            for light, desired in targets.items()
        }
        self._expected_updates.update(updates)
        try:
            await write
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
        bridge = Hue(bridge_ip=settings.bridge_ip, app_key=settings.app_key.get_secret_value())
    except ValidationError:
        raise ValueError("Check HUE_BRIDGE_IP and HUE_APP_KEY in the environment") from None
    async with bridge:
        yield HueLights(bridge, config, clock)


def _update(
    scene: Scene | Lamp | Unlit | None, seconds: float, levels: Levels | None = None
) -> LightUpdate:
    dynamics = DynamicsState(duration=round(seconds * 1000))
    if scene is None or isinstance(scene, Unlit):
        return LightUpdate(on=OnState(on=False), dynamics=dynamics)
    brightness = levels.brightness if levels else scene.brightness
    desired = LightUpdate(
        on=OnState(on=True), dimming=DimmingState(brightness=brightness), dynamics=dynamics
    )
    if scene.kelvin is not None:
        kelvin = levels.kelvin if levels else scene.kelvin
        desired.color_temperature = ColorTemperatureState(mirek=Color.from_kelvin(kelvin).mirek)
    if isinstance(scene, Lamp) and scene.color:
        desired.color = ColorState(xy=Color.from_hex(scene.color).xy)
    return desired
