"""Prepare room commands and scene recalls while the Hue event stream is open."""

import asyncio
import logging
from collections.abc import Mapping
from uuid import UUID

import httpx2
from hueify import Hue, HueEvent, HueifyError
from hueify.clip.models import (
    DeviceEvent,
    Light,
    LightUpdate,
    ResourceType,
    Room,
    Scene,
    SceneEvent,
)

from circadia.config import Config

_LOG = logging.getLogger(__name__)


class HueTargets:
    def __init__(self, hue: Hue) -> None:
        self._hue = hue
        self._groups: dict[UUID, UUID] = {}
        self._scenes: dict[UUID, Scene] = {}

    async def prepare(self, config: Config, lights: list[Light]) -> None:
        """Only use shortcuts for resources we could verify on this connection."""
        await asyncio.gather(self._rooms(config, lights), self._prepare_scenes(config))

    def changed(self, event: HueEvent) -> None:
        if event.type == ResourceType.SCENE:
            # Recalls update the active status without editing the saved scene.
            if (
                isinstance(event, SceneEvent)
                and event.operation == "update"
                and event.status is not None
                and event.actions is None
                and event.group is None
            ):
                return
            # A read already in flight must not repopulate the new cache.
            self._scenes = self._scenes.copy()
            self._scenes.pop(event.id, None)
        elif event.type == ResourceType.ROOM:
            self._groups.pop(event.id, None)
            self._scenes = {}
        elif event.type in (ResourceType.LIGHT, ResourceType.DEVICE) and (
            event.operation != "update"
            or (isinstance(event, DeviceEvent) and event.services is not None)
        ):
            self._groups.clear()
            self._scenes = {}

    def group(self, config: Config, room: str, targets: Mapping[UUID, LightUpdate]) -> UUID | None:
        room_id = config.rooms[room].settings.hue_room
        if room_id is None or room_id not in self._groups:
            return None
        if targets.keys() != set(config.lights_for(room)):
            return None
        first = next(iter(targets.values()))
        if any(update != first for update in targets.values()):
            return None
        return self._groups[room_id]

    async def scene(self, scene_id: UUID) -> Scene:
        scenes = self._scenes
        if scene_id not in scenes:
            scenes[scene_id] = await self._hue.scenes.by_id(scene_id).read()
        return scenes[scene_id]

    async def _rooms(self, config: Config, lights: list[Light]) -> None:
        wanted = {
            room.settings.hue_room: set(config.lights_for(name))
            for name, room in config.rooms.items()
            if room.settings.hue_room and len(room.settings.lamps) > 1
        }
        if not wanted or not lights:
            return
        try:
            rooms = await self._hue.clip.rooms.list()
            rooms.raise_for_errors()
        except (HueifyError, httpx2.HTTPError, ValueError, OSError) as exc:
            _LOG.warning("Using individual Hue lamps (%s)", type(exc).__name__)
            return
        for room in rooms.data:
            if room.id in wanted and _members(room, lights) == wanted[room.id]:
                for service in room.services:
                    if service.rtype == ResourceType.GROUPED_LIGHT:
                        self._groups[room.id] = service.rid

    async def _prepare_scenes(self, config: Config) -> None:
        wanted = set[UUID]()
        for room in config.rooms.values():
            wanted.update(room.settings.hue_scenes.values())
        if not wanted:
            return
        try:
            scenes = await self._hue.clip.scenes.list()
            scenes.raise_for_errors()
        except (HueifyError, httpx2.HTTPError, ValueError, OSError) as exc:
            _LOG.warning("Reading Hue scenes on demand (%s)", type(exc).__name__)
            return
        self._scenes = {scene.id: scene for scene in scenes.data if scene.id in wanted}


def _members(room: Room, lights: list[Light]) -> set[UUID]:
    # Include unconfigured siblings of a device. An unknown child might be another lamp.
    members = {service.rid for service in room.services if service.rtype == ResourceType.LIGHT}
    if not room.children:
        return set()
    for child in room.children:
        if child.rtype == ResourceType.LIGHT:
            members.add(child.rid)
        elif child.rtype == ResourceType.DEVICE:
            owned = {light.id for light in lights if light.owner.rid == child.rid}
            if not owned:
                return set()
            members.update(owned)
        else:
            return set()
    return members
