import asyncio
from collections.abc import Mapping
from uuid import UUID

import httpx2
import structlog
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

_LOG = structlog.get_logger(__name__)


class HueTargets:
    def __init__(self, hue: Hue) -> None:
        self._hue = hue
        self._groups: dict[UUID, UUID] = {}
        self._scenes: dict[UUID, Scene] = {}

    async def prepare(self, config: Config, lights: list[Light]) -> None:
        await asyncio.gather(self._rooms(config, lights), self._prepare_scenes(config))

    def changed(self, event: HueEvent) -> None:
        if event.type == ResourceType.SCENE:
            only_recalled = (
                isinstance(event, SceneEvent)
                and event.operation == "update"
                and event.status is not None
                and event.actions is None
                and event.group is None
            )
            if only_recalled:
                return
            self._scenes = {
                key: scene for key, scene in self._scenes.items() if key != event.id
            }
        elif event.type == ResourceType.ROOM:
            self._groups.pop(event.id, None)
            self._scenes = {}
        elif _membership_changed(event):
            self._groups.clear()
            self._scenes = {}

    def group(
        self, config: Config, room: str, targets: Mapping[UUID, LightUpdate]
    ) -> UUID | None:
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
        cache_when_asked = self._scenes
        if scene_id not in cache_when_asked:
            cache_when_asked[scene_id] = await self._hue.scenes.by_id(scene_id).read()
        return cache_when_asked[scene_id]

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
            _LOG.warning(
                "hue.rooms_unavailable",
                fallback="individual_lamps",
                error_type=type(exc).__name__,
            )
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
            _LOG.warning(
                "hue.scenes_unavailable",
                fallback="read_on_demand",
                error_type=type(exc).__name__,
            )
            return
        self._scenes = {scene.id: scene for scene in scenes.data if scene.id in wanted}


def _membership_changed(event: HueEvent) -> bool:
    if event.type not in (ResourceType.LIGHT, ResourceType.DEVICE):
        return False
    if event.operation != "update":
        return True
    return isinstance(event, DeviceEvent) and event.services is not None


def _members(room: Room, lights: list[Light]) -> set[UUID]:
    members = {
        service.rid for service in room.services if service.rtype == ResourceType.LIGHT
    }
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
