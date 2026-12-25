import asyncio
import logging
from collections.abc import Callable, Mapping
from uuid import UUID

import httpx2
from hueify import Hue, HueifyError
from hueify.clip.models import (
    ColorState,
    ColorTemperatureState,
    DimmingState,
    Light,
    LightEvent,
    LightUpdate,
    OnState,
    ZigbeeConnectivityEvent,
)

from circadia.adapters.fade import fade_over
from circadia.adapters.feedback import ExpectedUpdate, changed_properties
from circadia.application import Clock
from circadia.domain import (
    LIGHT_RECOVERY_SECONDS,
    LightAvailabilityEvent,
    ManualLightChangeEvent,
)

_LOG = logging.getLogger(__name__)
_BRIGHTNESS_ROUNDING = 0.6
_MIREK_ROUNDING = 1
_COLOR_ROUNDING = 0.002
type _Report = Callable[[str, ManualLightChangeEvent | LightAvailabilityEvent], None]


class Reachability:
    def __init__(self, hue: Hue, clock: Clock, rooms: Mapping[UUID, str]) -> None:
        self._hue = hue
        self._clock = clock
        self._rooms = rooms
        self._last: dict[UUID, LightUpdate] = {}
        self._inventory: dict[UUID, Light] = {}
        self._lights_by_device: dict[UUID, set[UUID]] = {}
        self._device_by_link: dict[UUID, UUID] = {}
        self._offline: set[UUID] = set()
        self._settling: dict[UUID, float] = {}

    def restarting(self, light: UUID) -> bool:
        return light in self._offline or self._clock.elapsed() < self._settling.get(
            light, 0
        )

    def room_is_on(self, room: str) -> bool | None:
        states = set()
        for key, name in self._rooms.items():
            if name == room and self.available(key):
                last = self._last.get(key)
                states.add(last.is_on if last else None)
        if True in states:
            return True
        return None if not states or None in states else False

    def available(self, light: UUID) -> bool:
        return light not in self._offline

    def forget(self, light: UUID) -> None:
        self._last.pop(light, None)
        self._settling.pop(light, None)
        self._offline.discard(light)
        for lights in self._lights_by_device.values():
            lights.discard(light)

    def limit_levels(self, light: UUID, update: LightUpdate) -> None:
        device = self._inventory.get(light)
        if device is None:
            return
        if device.dimming is None:
            update.dimming = None
        elif update.dimming and device.dimming.min_dim_level is not None:
            update.dimming.brightness = max(
                update.dimming.brightness, device.dimming.min_dim_level
            )
        if device.color_temperature is None:
            update.color_temperature = None
        elif update.color_temperature and update.mirek is not None:
            limits = device.color_temperature.mirek_schema
            if limits:
                update.color_temperature.mirek = max(
                    limits.mirek_minimum, min(update.mirek, limits.mirek_maximum)
                )
        if device.color is None:
            update.color = None

    def remember(self, light: UUID, update: Light | LightEvent | LightUpdate) -> None:
        saved = self._last.setdefault(light, LightUpdate())
        if update.is_on is not None:
            saved.on = OnState(on=update.is_on)
        if update.brightness is not None:
            saved.dimming = DimmingState(brightness=update.brightness)
        if (
            update.mirek is not None
            and update.color_temperature
            and update.color_temperature.mirek_valid is not False
        ):
            saved.color_temperature = ColorTemperatureState(mirek=update.mirek)
            saved.color = None
        elif update.xy is not None:
            saved.color = ColorState(xy=update.xy)
            saved.color_temperature = None

    def restore(self, light: UUID, seconds: float) -> LightUpdate | None:
        saved = self._last.get(light)
        if saved is None or saved.is_on is None:
            return None
        desired = (
            saved.model_copy() if saved.is_on else LightUpdate(on=OnState(on=False))
        )
        desired.dynamics = fade_over(seconds)
        return desired

    def update(self, event: ZigbeeConnectivityEvent, report: _Report) -> None:
        if event.owner is not None:
            self._device_by_link[event.id] = event.owner.rid
        self._update(event.id, event.status, report)

    async def refresh(
        self, report: _Report, expected: Mapping[UUID, ExpectedUpdate]
    ) -> list[Light]:
        try:
            return await self._refresh(report, expected)
        except (HueifyError, httpx2.HTTPError, ValueError, OSError) as exc:
            _LOG.warning(
                "Hue connectivity snapshot unavailable (%s)", type(exc).__name__
            )
            return []

    async def _refresh(
        self, report: _Report, expected: Mapping[UUID, ExpectedUpdate]
    ) -> list[Light]:
        lights, links = await asyncio.gather(
            self._hue.clip.lights.list(), self._hue.clip.zigbee_connectivity.list()
        )
        lights.raise_for_errors()
        links.raise_for_errors()
        self._lights_by_device.clear()
        self._inventory = {
            light.id: light for light in lights.data if light.id in self._rooms
        }
        for light in lights.data:
            if light.id in self._rooms:
                self._lights_by_device.setdefault(light.owner.rid, set()).add(light.id)
        self._device_by_link = {
            link.id: link.owner.rid for link in links.data if link.owner is not None
        }
        for link in links.data:
            self._update(link.id, link.status, report)
        changed: dict[UUID, frozenset[str]] = {}
        for light in lights.data:
            if light.id not in self._rooms or self.restarting(light.id):
                continue
            previous = self._last.get(light.id)
            if previous is not None:
                delta = _snapshot_delta(previous, light)
                echo = expected.get(light.id)
                if echo and echo.matches(delta, self._clock.elapsed()):
                    continue
                if properties := changed_properties(delta):
                    changed[light.id] = properties
            self.remember(light.id, light)
        for key, properties in changed.items():
            room = self._rooms[key]
            report(
                room,
                ManualLightChangeEvent(
                    on=self.room_is_on(room), light=str(key), properties=properties
                ),
            )
        return lights.data

    def _update(self, link: UUID, status: str | None, report: _Report) -> None:
        device = self._device_by_link.get(link)
        if device is None or status not in (
            "connected",
            "connectivity_issue",
            "disconnected",
        ):
            return
        online = status == "connected"
        for light in self._lights_by_device.get(device, set()):
            if online == self.available(light):
                continue
            if online:
                self._offline.remove(light)
                self._settling[light] = self._clock.elapsed() + LIGHT_RECOVERY_SECONDS
            else:
                self._offline.add(light)
            report(
                self._rooms[light], LightAvailabilityEvent(str(light), online=online)
            )


def _snapshot_delta(previous: LightUpdate, light: Light) -> LightEvent:
    data: dict[str, object] = {"id": light.id}
    if previous.is_on is not None and previous.is_on != light.is_on:
        data["on"] = light.on
    if light.is_on:
        if (
            previous.brightness is not None
            and light.brightness is not None
            and abs(previous.brightness - light.brightness) > _BRIGHTNESS_ROUNDING
        ):
            data["dimming"] = {"brightness": light.brightness}
        if (
            previous.mirek is not None
            and light.mirek is not None
            and light.color_temperature
        ):
            switched_to_color = (
                light.color_temperature.mirek_valid is False and light.xy
            )
            if switched_to_color:
                data["color"] = light.color
            elif abs(previous.mirek - light.mirek) > _MIREK_ROUNDING:
                data["color_temperature"] = light.color_temperature
        if previous.xy and light.xy:
            shift = max(
                abs(previous.xy.x - light.xy.x), abs(previous.xy.y - light.xy.y)
            )
            if shift > _COLOR_ROUNDING:
                data["color"] = light.color
    return LightEvent.model_validate(data)
