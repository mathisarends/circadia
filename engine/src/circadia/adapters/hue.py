from __future__ import annotations

import asyncio
import copy
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable, Mapping, Set
from contextlib import asynccontextmanager
from math import inf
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
    LightUpdate,
    OnState,
    ResourceType,
    ZigbeeConnectivityEvent,
)
from pydantic import ValidationError

from circadia.adapters.fade import fade_over
from circadia.adapters.feedback import ExpectedUpdate, changed_properties
from circadia.adapters.hue_targets import HueTargets
from circadia.adapters.reachability import Reachability
from circadia.adapters.timeline import Capture, Light, Origin
from circadia.application import Clock, LightUnavailable
from circadia.config import Config, HueScene, HueSettings, Recipe, Setting
from circadia.domain import (
    ApplyScene,
    Dim,
    Levels,
    LightAvailabilityEvent,
    LightCommand,
    ManualLightChangeEvent,
    RestoreManual,
    TurnOff,
    Undim,
)

_LOG = logging.getLogger(__name__)
_INITIAL_RETRY_SECONDS = 1
_MAX_RETRY_SECONDS = 30
type _Report = Callable[[str, ManualLightChangeEvent | LightAvailabilityEvent], None]


class HueLights:
    def __init__(self, hue: Hue, config: Config, clock: Clock) -> None:
        self._hue = hue
        self.capture: Capture | None = None
        self._config = config
        self._clock = clock
        self._rooms_by_light = _rooms_by_light(config)
        self._expected_updates: dict[UUID, ExpectedUpdate] = {}
        self._reachability = Reachability(hue, clock, self._rooms_by_light)
        self._targets = HueTargets(hue)
        self._watch_deadline: asyncio.Timeout | None = None

    def rebind(self, config: Config) -> None:
        previous = self._config
        self._config = config
        before = dict(self._rooms_by_light)
        after = _rooms_by_light(config)
        if after == before and _bindings(config) == _bindings(previous):
            return
        self._targets = HueTargets(self._hue)
        for light, room in before.items():
            if after.get(light) != room:
                self._expected_updates.pop(light, None)
                self._reachability.forget(light)
        self._rooms_by_light.clear()
        self._rooms_by_light.update(after)
        if self._watch_deadline is not None:
            self._watch_deadline.reschedule(asyncio.get_running_loop().time())

    async def follow(self, report: _Report) -> None:
        await _follow_bridge(self._hue, lambda: self._watch_until_rebind(report))

    async def apply(self, room: str, command: LightCommand) -> bool | None:
        if not self._hue.events.connected:
            raise LightUnavailable("Hue event stream disconnected")
        lights = self._config.lights_for(room)
        available = tuple(
            light for light in lights if self._reachability.available(light)
        )
        if not available:
            raise LightUnavailable("No reachable lights in the room")
        seconds = command.transition_seconds
        try:
            match command:
                case TurnOff():
                    off = _update(Setting(0), seconds)
                    await self._apply_lamps(
                        room, dict.fromkeys(available, off), seconds
                    )
                case Dim():
                    await self._dim(available, command)
                case Undim():
                    await self._undim(available, seconds)
                case RestoreManual():
                    targets = self._restore(available, command.lights, seconds)
                    await self._apply_lamps(room, targets, seconds)
                case ApplyScene():
                    await self._apply_scene(room, command, available)
        except (HueifyError, httpx2.HTTPError, OSError, ValueError) as exc:
            raise LightUnavailable(str(exc)) from exc
        return self._reachability.room_is_on(room)

    async def _watch_until_rebind(self, report: _Report) -> bool:
        def missed(
            room: str, event: ManualLightChangeEvent | LightAvailabilityEvent
        ) -> None:
            if isinstance(event, ManualLightChangeEvent) and event.light is not None:
                self._expected_updates.pop(UUID(event.light), None)
            report(room, event)

        try:
            async with asyncio.timeout(None) as deadline:
                self._watch_deadline = deadline
                try:
                    async with self._hue.watch() as changes_in_order:
                        lights = await self._reachability.refresh(
                            missed, self._expected_updates
                        )
                        if self.capture is not None:
                            for lamp in lights:
                                current = self._reachability.restore(lamp.id, 0)
                                if current and not self._reachability.restarting(
                                    lamp.id
                                ):
                                    self._observe(lamp.id, current, Origin.UNKNOWN)
                        await self._targets.prepare(self._config, lights)
                        async for event in changes_in_order:
                            self._handle(event, report)
                finally:
                    self._targets = HueTargets(self._hue)
                    self._watch_deadline = None
        except TimeoutError:
            if deadline.expired():
                return True
            raise
        return False

    def _handle(self, event: HueEvent, report: _Report) -> None:
        self._targets.changed(event)
        match event:
            case LightEvent():
                self._light_changed(event, report)
            case ZigbeeConnectivityEvent():
                self._reachability.update(event, report)

    def _light_changed(self, event: LightEvent, report: _Report) -> None:
        room = self._rooms_by_light.get(event.id)
        properties = changed_properties(event)
        if room is None:
            return
        echo = self._expected_updates.get(event.id)
        matches = echo is not None and echo.matches(event, self._clock.elapsed())
        if not properties or self._reachability.restarting(event.id) or matches:
            return
        self._reachability.remember(event.id, event)
        self._observe(event.id, event, Origin.MANUAL)
        self._expected_updates.pop(event.id, None)
        on = self._reachability.room_is_on(room)
        feedback_after_off = on is False and event.is_on is None
        if feedback_after_off:
            return
        report(
            room,
            ManualLightChangeEvent(on=on, light=str(event.id), properties=properties),
        )

    async def _apply_scene(
        self, room: str, command: ApplyScene, available: tuple[UUID, ...]
    ) -> None:
        scene = self._scene(room, command.scene)
        seconds = command.transition_seconds
        eligible = {key for key in available if str(key) not in command.protected}
        if command.only:
            eligible = {key for key in eligible if str(key) in command.only}
        targets = self._restore(available, command.restore, seconds)
        zoned = self._zone_updates(room, command, eligible)
        targets.update(zoned)
        eligible -= zoned.keys()
        if not eligible:
            await self._apply_lamps(room, targets, seconds)
            return
        if isinstance(scene, HueScene):
            actions = await self._native_actions(scene.id, room)
            adjusted = self._adjusted_actions(scene, actions, command)
            if scene.native and actions.keys() <= eligible and not targets:
                native = self._hue.scenes.by_id(scene.id)
                recall = native.activate(
                    fade=seconds, brightness=scene.brightness, dynamic=scene.dynamic
                )
                await self._write(adjusted, recall, seconds, dynamic=scene.dynamic)
                return
            for key, action in adjusted.items():
                if key in eligible:
                    targets[key] = copy.replace(action, dynamics=fade_over(seconds))
        else:
            for key in eligible:
                targets[key] = _update(scene[key], seconds, command.levels)
                if command.levels:
                    self._reachability.limit_levels(key, targets[key])
        await self._apply_lamps(room, targets, seconds)

    def _adjusted_actions(
        self, scene: HueScene, actions: Mapping[UUID, LightUpdate], command: ApplyScene
    ) -> dict[UUID, LightUpdate]:
        factor = scene.brightness_factor
        daylight = 1.0
        if scene.adaptive and command.levels is not None:
            daylight = command.levels.brightness / 100
        unchanged = scene.brightness is None and factor is None and daylight == 1
        adjusted = {}
        for key, action in actions.items():
            level = (
                scene.brightness if scene.brightness is not None else action.brightness
            )
            if action.is_on is False or level is None or unchanged:
                adjusted[key] = action
            else:
                if factor is not None:
                    level *= factor
                target = action.model_copy(deep=True)
                target.dimming = DimmingState(brightness=level * daylight)
                self._reachability.limit_levels(key, target)
                adjusted[key] = target
        for key, setting in scene.lamps.items():
            adjusted[key] = _update(setting, command.transition_seconds)
        return adjusted

    def _zone_updates(
        self, room: str, command: ApplyScene, eligible: Set[UUID]
    ) -> dict[UUID, LightUpdate]:
        updates = {}
        for choice in command.zones:
            key = UUID(choice.light)
            if key in eligible:
                recipe = self._scene(room, choice.scene)
                if isinstance(recipe, HueScene):
                    raise LightUnavailable(
                        f"A rule cannot use the Hue scene {choice.scene}"
                    )
                updates[key] = _update(recipe[key], command.transition_seconds)
        return updates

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

    async def _dim(self, available: tuple[UUID, ...], command: Dim) -> None:
        seconds = command.transition_seconds
        sent = self._clock.elapsed()
        until_next_write = inf
        writes = []
        for light in available:
            present = self._current_setting(light)
            if present is None or not present.is_on or present.brightness is None:
                continue
            target = _brightness_only(
                present.brightness * command.brightness_share, seconds
            )
            self._reachability.limit_levels(light, target)
            if target.brightness is None or target.brightness >= present.brightness:
                continue
            desired = copy.replace(present, dimming=target.dimming)
            echo = ExpectedUpdate(
                desired,
                present,
                sent,
                seconds,
                echo_after_fade_seconds=until_next_write,
            )
            writes.append(self._expect({light: echo}, self._send(light, target)))
        await _await_whole_batch(writes)

    async def _undim(self, available: tuple[UUID, ...], seconds: float) -> None:
        sent = self._clock.elapsed()
        writes = []
        for light in available:
            desired = self._reachability.restore(light, seconds)
            if desired is None or not desired.is_on or desired.brightness is None:
                continue
            target = _brightness_only(desired.brightness, seconds)
            echo = ExpectedUpdate(desired, self._current_setting(light), sent, seconds)
            writes.append(self._expect({light: echo}, self._send(light, target)))
        await _await_whole_batch(writes)

    def _current_setting(self, light: UUID) -> LightUpdate | None:
        known = self._reachability.restore(light, 0)
        echo = self._expected_updates.get(light)
        if known is None or not known.is_on or echo is None:
            return known
        brightness = echo.brightness_at(self._clock.elapsed())
        if brightness is not None:
            known.dimming = DimmingState(brightness=brightness)
        return known

    def _scene(self, room: str, name: str) -> Recipe | HueScene:
        scene = self._config.rooms[room].scenes.get(name)
        if scene is None:
            raise LightUnavailable(f"Scene {name} is no longer configured")
        return scene

    async def _native_actions(
        self, scene_id: UUID, room: str
    ) -> dict[UUID, LightUpdate]:
        policy_before_read = self._config.rooms[room].policy
        scene = await self._targets.scene(scene_id)
        targets = {entry.target.rid: entry.action for entry in scene.actions}
        if (
            not targets
            or not {str(light) for light in targets} <= set(policy_before_read.lights)
            or any(entry.target.rtype != ResourceType.LIGHT for entry in scene.actions)
        ):
            raise LightUnavailable(
                f"Hue scene {scene_id} must target lights assigned to this room"
            )
        for rule in policy_before_read.rules.zones:
            if any(UUID(light) not in targets for light in rule.lights):
                raise LightUnavailable(
                    f"Hue scene {scene_id} must cover the lamps of all rules"
                )
        return targets

    async def _apply_lamps(
        self, room: str, targets: Mapping[UUID, LightUpdate], seconds: float
    ) -> None:
        group = self._targets.group(self._config, room, targets)
        if group is not None:
            update = next(iter(targets.values()))
            await self._write(targets, self._send_group(group, update), seconds)
            return
        writes = []
        for light, desired in targets.items():
            writes.append(
                self._write({light: desired}, self._send(light, desired), seconds)
            )
        await _await_whole_batch(writes)

    async def _send_group(self, group: UUID, desired: LightUpdate) -> None:
        response = await self._hue.clip.grouped_lights.update(group, desired)
        response.raise_for_errors()

    async def _send(self, light: UUID, desired: LightUpdate) -> None:
        response = await self._hue.clip.lights.update(light, desired)
        response.raise_for_errors()

    async def _write(
        self,
        targets: Mapping[UUID, LightUpdate],
        write: Awaitable[None],
        seconds: float,
        *,
        dynamic: bool = False,
    ) -> None:
        sent = self._clock.elapsed()
        updates = {
            light: ExpectedUpdate(
                desired, self._current_setting(light), sent, seconds, dynamic=dynamic
            )
            for light, desired in targets.items()
        }
        await self._expect(updates, write)
        for light, expected in updates.items():
            if self._expected_updates.get(
                light
            ) is expected and self._reachability.available(light):
                self._reachability.remember(light, expected.desired)
                self._observe(light, expected.desired, Origin.AUTOMATIC)

    def _observe(
        self, key: UUID, update: LightUpdate | LightEvent, origin: Origin
    ) -> None:
        room = self._rooms_by_light.get(key)
        if self.capture is None or room is None:
            return
        properties = (
            tuple(sorted(changed_properties(update)))
            if isinstance(update, LightEvent)
            else ()
        )
        light = Light(
            origin=origin,
            snapshot=origin is Origin.UNKNOWN,
            on=update.is_on,
            brightness=update.brightness,
            mirek=update.mirek,
            properties=properties,
        )
        self.capture.lamp(room, str(key), light)

    async def _expect(
        self, updates: Mapping[UUID, ExpectedUpdate], write: Awaitable[None]
    ) -> None:
        self._expected_updates.update(updates)
        try:
            await write
        except BaseException:
            for light, expected in updates.items():
                if self._expected_updates.get(light) is expected:
                    del self._expected_updates[light]
            raise


@asynccontextmanager
async def connect_hue(config: Config, clock: Clock) -> AsyncGenerator[HueLights]:
    async with _open_bridge() as bridge:
        yield HueLights(bridge, config, clock)


def _open_bridge() -> Hue:
    try:
        settings = HueSettings()
        shared_with_event_stream = httpx2.AsyncHTTPTransport(http2=True, verify=False)
        return Hue(
            bridge_ip=settings.bridge_ip,
            app_key=settings.app_key.get_secret_value(),
            transport=shared_with_event_stream,
        )
    except ValidationError:
        raise ValueError(
            "Check HUE_BRIDGE_IP and HUE_APP_KEY in the environment"
        ) from None


async def _follow_bridge(
    hue: Hue, watch_until_rebind: Callable[[], Awaitable[bool]]
) -> None:
    async with asyncio.TaskGroup() as tasks:
        observer: asyncio.Task[None] | None = None
        async for status in hue.events.watch_connection():
            if observer is not None:
                if status.connected:
                    continue
                observer.cancel()
                await asyncio.wait([observer])
            observer = tasks.create_task(_observe(watch_until_rebind))


async def _observe(watch_until_rebind: Callable[[], Awaitable[bool]]) -> None:
    retry_seconds = _INITIAL_RETRY_SECONDS
    while True:
        try:
            rebound = await watch_until_rebind()
            if not rebound:
                return
        except EventOverflowError:
            _LOG.warning("Fell behind the Hue events. Reading the current state again.")
        except StreamAuthenticationError:
            await asyncio.sleep(retry_seconds)
            retry_seconds = min(_MAX_RETRY_SECONDS, retry_seconds * 2)


def _bindings(config: Config) -> dict[str, tuple[UUID | None, Mapping[str, UUID]]]:
    return {
        name: (room.settings.hue_room, room.settings.hue_scenes)
        for name, room in config.rooms.items()
    }


def _rooms_by_light(config: Config) -> dict[UUID, str]:
    rooms: dict[UUID, str] = {}
    for room in config.rooms:
        for light in config.lights_for(room):
            rooms[light] = room
    return rooms


async def _await_whole_batch(writes: Iterable[Awaitable[None]]) -> None:
    results = await asyncio.gather(*writes, return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result


def _brightness_only(percent: float, seconds: float) -> LightUpdate:
    return LightUpdate(
        dimming=DimmingState(brightness=percent),
        dynamics=fade_over(seconds),
    )


def _update(
    setting: Setting, seconds: float, levels: Levels | None = None
) -> LightUpdate:
    dynamics = fade_over(seconds)
    if setting.brightness == 0:
        return LightUpdate(on=OnState(on=False), dynamics=dynamics)
    brightness = levels.brightness if levels else setting.brightness
    desired = LightUpdate(
        on=OnState(on=True),
        dimming=DimmingState(brightness=brightness),
        dynamics=dynamics,
    )
    if setting.kelvin is not None:
        kelvin = levels.kelvin if levels else setting.kelvin
        desired.color_temperature = ColorTemperatureState(
            mirek=Color.from_kelvin(kelvin).mirek
        )
    if setting.color is not None:
        desired.color = ColorState(xy=Color.from_hex(setting.color).xy)
    return desired
