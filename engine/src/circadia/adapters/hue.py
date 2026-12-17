from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from math import inf
from uuid import UUID, uuid4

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
from circadia.adapters.hue_targets import HueTargets
from circadia.adapters.reachability import Reachability
from circadia.application import Clock, Journal, LightUnavailable, correlated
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
        self.history: Journal | None = None
        self._hue = hue
        self._config = config
        self._clock = clock
        self._rooms_by_light = _rooms_by_light(config)
        self._expected_updates: dict[UUID, ExpectedUpdate] = {}
        self._reachability = Reachability(hue, clock, self._rooms_by_light)
        self._targets = HueTargets(hue)
        self._session: asyncio.Timeout | None = None

    def rebind(self, config: Config) -> None:
        """Follow the lamps and scenes of another configuration from now on."""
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
        if self._session is not None:
            # Start over with a fresh snapshot, which tells the new room about its lamps.
            self._session.reschedule(asyncio.get_running_loop().time())

    async def follow(self, report: _Report) -> None:
        """Report external adjustments and light connectivity until cancelled."""
        await _follow_bridge(self._hue, lambda: self._watch(report))

    async def apply(self, room: str, command: LightCommand) -> bool | None:
        if not self._hue.events.connected:
            raise LightUnavailable("Hue event stream disconnected")
        lights = self._config.lights_for(room)
        available = tuple(light for light in lights if self._reachability.available(light))
        if not available:
            raise LightUnavailable("No reachable lights in the room")
        seconds = command.transition_seconds
        try:
            match command:
                case TurnOff():
                    off = _update(Setting(0), seconds)
                    await self._apply_lamps(room, dict.fromkeys(available, off), seconds)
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

    async def _watch(self, report: _Report) -> bool:
        """Report changes until the stream ends. Return whether to start over after a rebind."""

        def missed(room: str, event: ManualLightChangeEvent | LightAvailabilityEvent) -> None:
            if isinstance(event, ManualLightChangeEvent) and event.light is not None:
                self._expected_updates.pop(UUID(event.light), None)
            report(room, event)

        try:
            async with asyncio.timeout(None) as session:
                self._session = session
                try:
                    # A lamp's startup reports only make sense after its connectivity change,
                    # so one watch keeps both resource types in order.
                    async with self._hue.watch() as changes:
                        lights = await self._reachability.refresh(
                            missed, self._expected_updates, history=self.history
                        )
                        await self._targets.prepare(self._config, lights)
                        async for event in changes:
                            self._handle(event, report)
                finally:
                    self._targets = HueTargets(self._hue)
                    self._session = None
        except TimeoutError:
            if session.expired():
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
        cause = echo.cause if matches and echo is not None else None
        if self.history is not None and not matches:
            cause = uuid4().hex
        with correlated(cause):
            if self.history is not None:
                self.history.record("hue", room, event=event, echo=matches)
            if not properties or self._reachability.restarting(event.id) or matches:
                return
            self._reachability.remember(event.id, event)
            self._expected_updates.pop(event.id, None)
            on = self._reachability.room_is_on(room)
            if on is False and event.is_on is None:
                # Final brightness feedback after power-off is not a new choice.
                return
            report(room, ManualLightChangeEvent(on, str(event.id), properties))

    async def _apply_scene(
        self, room: str, command: ApplyScene, available: tuple[UUID, ...]
    ) -> None:
        scene = self._scene(room, command.scene)
        seconds = command.transition_seconds
        eligible = {key for key in available if str(key) not in command.protected}
        if command.only:
            eligible = {key for key in eligible if str(key) in command.only}
        targets = self._restore(available, command.restore, seconds)
        for choice in command.zones:
            key = UUID(choice.light)
            if key in eligible:
                recipe = self._scene(room, choice.scene)
                if isinstance(recipe, HueScene):
                    raise LightUnavailable(f"A rule cannot use the Hue scene {choice.scene}")
                targets[key] = _update(recipe[key], seconds)
                eligible.remove(key)
        if not eligible:
            await self._apply_lamps(room, targets, seconds)
            return
        if isinstance(scene, HueScene):
            actions = await self._native_actions(scene.id, room)
            if actions.keys() <= eligible and not targets:
                native = self._hue.scenes.by_id(scene.id)
                await self._write(actions, native.activate(fade=seconds), seconds)
                return
            # A native recall cannot exclude protected lights. Send only the
            # eligible scene actions, with the same fade and echo tracking.
            for key, action in actions.items():
                if key in eligible:
                    fade = DynamicsState(duration=round(seconds * 1000))
                    targets[key] = action.model_copy(update={"dynamics": fade})
        else:
            for key in eligible:
                targets[key] = _update(scene[key], seconds, command.levels)
                if command.levels:
                    self._reachability.limit_levels(key, targets[key])
        await self._apply_lamps(room, targets, seconds)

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
        """Lower the lit lamps for a while and remember how bright they should be."""
        seconds = command.transition_seconds
        sent = self._clock.elapsed()
        writes = []
        for light in available:
            present = self._present(light)
            if present is None or not present.is_on or present.brightness is None:
                continue
            target = _brightness(present.brightness * command.share, seconds)
            self._reachability.limit_levels(light, target)
            if target.brightness is None or target.brightness >= present.brightness:
                continue
            desired = present.model_copy(update={"dimming": target.dimming})
            # The bridge may repeat the dimmed brightness at any time until the next write.
            echo = ExpectedUpdate(desired, present, sent, seconds, echo_seconds=inf)
            writes.append(self._expect({light: echo}, self._send(light, target)))
        await _finish(writes)

    async def _undim(self, available: tuple[UUID, ...], seconds: float) -> None:
        sent = self._clock.elapsed()
        writes = []
        for light in available:
            desired = self._reachability.restore(light, seconds)
            if desired is None or not desired.is_on or desired.brightness is None:
                continue
            # Leave out the color, as writing it would stop the effect of a Hue scene.
            target = _brightness(desired.brightness, seconds)
            echo = ExpectedUpdate(desired, self._present(light), sent, seconds)
            writes.append(self._expect({light: echo}, self._send(light, target)))
        await _finish(writes)

    def _present(self, light: UUID) -> LightUpdate | None:
        """Return the last setting of a lamp with the brightness it has reached by now."""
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

    async def _native_actions(self, scene_id: UUID, room: str) -> dict[UUID, LightUpdate]:
        # Another configuration can arrive while the bridge answers.
        policy = self._config.rooms[room].policy
        scene = await self._targets.scene(scene_id)
        targets = {entry.target.rid: entry.action for entry in scene.actions}
        if (
            not targets
            or not {str(light) for light in targets} <= set(policy.lights)
            or any(entry.target.rtype != ResourceType.LIGHT for entry in scene.actions)
        ):
            raise LightUnavailable(f"Hue scene {scene_id} must target lights assigned to this room")
        for rule in policy.rules.zones:
            if any(UUID(light) not in targets for light in rule.lights):
                raise LightUnavailable(f"Hue scene {scene_id} must cover the lamps of all rules")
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
            writes.append(self._write({light: desired}, self._send(light, desired), seconds))
        await _finish(writes)

    async def _send_group(self, group: UUID, desired: LightUpdate) -> None:
        response = await self._hue.clip.grouped_lights.update(group, desired)
        response.raise_for_errors()

    async def _send(self, light: UUID, desired: LightUpdate) -> None:
        response = await self._hue.clip.lights.update(light, desired)
        response.raise_for_errors()

    async def _write(
        self, targets: Mapping[UUID, LightUpdate], write: Awaitable[None], seconds: float
    ) -> None:
        sent = self._clock.elapsed()
        updates = {
            light: ExpectedUpdate(desired, self._present(light), sent, seconds)
            for light, desired in targets.items()
        }
        await self._expect(updates, write)
        for light, expected in updates.items():
            if self._expected_updates.get(light) is expected and self._reachability.available(
                light
            ):
                self._reachability.remember(light, expected.desired)

    async def _expect(self, updates: Mapping[UUID, ExpectedUpdate], write: Awaitable[None]) -> None:
        """Recognize the feedback of a write, unless the write fails."""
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
    """Connect to the bridge that HUE_BRIDGE_IP and HUE_APP_KEY name."""
    try:
        settings = HueSettings()
        # Writes share the HTTP/2 connection of the event stream, which never goes idle.
        # On a connection of their own, the first write after five idle seconds, such as
        # the one for a motion sensor, would first wait about 150 ms for a TLS handshake.
        connection = httpx2.AsyncHTTPTransport(http2=True, verify=False)
        return Hue(
            bridge_ip=settings.bridge_ip,
            app_key=settings.app_key.get_secret_value(),
            transport=connection,
        )
    except ValidationError:
        raise ValueError("Check HUE_BRIDGE_IP and HUE_APP_KEY in the environment") from None


async def _follow_bridge(hue: Hue, watch: Callable[[], Awaitable[bool]]) -> None:
    """Run `watch` for every connection of the event stream, until cancelled.

    `watch` subscribes, then reads the current state and handles the events. It returns
    whether to start over at once, or False once the stream has ended. After falling
    behind it starts over too, and after a rejected key it waits before trying again.
    """
    async with asyncio.TaskGroup() as tasks:
        observer: asyncio.Task[None] | None = None
        async for status in hue.events.watch_connection():
            if observer is not None:
                if status.connected:
                    continue
                # An outage loses events. The next observer subscribes while the
                # stream is down and reads the current state once it is back.
                observer.cancel()
                await asyncio.wait([observer])
            observer = tasks.create_task(_observe(watch))


async def _observe(watch: Callable[[], Awaitable[bool]]) -> None:
    retry_seconds = _INITIAL_RETRY_SECONDS
    while True:
        try:
            if not await watch():
                return
        except EventOverflowError:
            _LOG.warning("Fell behind the Hue events. Reading the current state again.")
        except StreamAuthenticationError:
            # hueify logs the rejected key and gives up. A new watch tries again.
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


async def _finish(writes: Iterable[Awaitable[None]]) -> None:
    # Wait for the whole batch even on partial failure so a late lamp cannot
    # overwrite the next command in the room queue.
    results = await asyncio.gather(*writes, return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result


def _brightness(percent: float, seconds: float) -> LightUpdate:
    return LightUpdate(
        dimming=DimmingState(brightness=percent),
        dynamics=DynamicsState(duration=round(seconds * 1000)),
    )


def _update(setting: Setting, seconds: float, levels: Levels | None = None) -> LightUpdate:
    dynamics = DynamicsState(duration=round(seconds * 1000))
    if setting.brightness == 0:
        return LightUpdate(on=OnState(on=False), dynamics=dynamics)
    brightness = levels.brightness if levels else setting.brightness
    desired = LightUpdate(
        on=OnState(on=True), dimming=DimmingState(brightness=brightness), dynamics=dynamics
    )
    if setting.kelvin is not None:
        kelvin = levels.kelvin if levels else setting.kelvin
        desired.color_temperature = ColorTemperatureState(mirek=Color.from_kelvin(kelvin).mirek)
    if setting.color is not None:
        desired.color = ColorState(xy=Color.from_hex(setting.color).xy)
    return desired
