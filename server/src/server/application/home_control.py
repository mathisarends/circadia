"""What screens may change: the floor plan for everyone, and the light of a room."""

import asyncio
from collections.abc import Callable, Iterable
from typing import Protocol

from circadia.domain import (
    ModeEvent,
    OffRequestedEvent,
    PauseAutomaticScenesEvent,
    ResumeAutomaticScenesEvent,
    RoomRequest,
    SceneRequestedEvent,
)
from server.application.home_view import HomeView, RoomInfo
from server.domain.floorplan import Floorplan, FloorplanRoom, RoomDevices, floorplan_of


class FloorplanStore(Protocol):
    async def load(self) -> Floorplan:
        """Return the saved plan, or an empty one before the first save."""

    async def save(self, plan: Floorplan) -> None:
        """Replace the saved plan as a whole, or raise OSError and keep the previous one."""


class RoomRequests(Protocol):
    async def send(self, room: str, request: RoomRequest) -> None:
        """Hand the request to the engine, or raise RequestNotDelivered."""


class RoomNotFound(LookupError):
    """The configuration automates no room of this name."""


class SceneNotFound(LookupError):
    """The room has no scene of this name."""


class ModeNotFound(LookupError):
    """The room has no mode of this name."""


class RequestNotDelivered(RuntimeError):
    """The engine cannot be reached, so the request would get lost."""


class FloorplanEditor:
    """Check a change of the floor plan, save it, and only then show it to every screen."""

    def __init__(self, view: HomeView, store: FloorplanStore) -> None:
        self._view = view
        self._store = store
        self._equipment = {
            room.id: RoomDevices(
                lamps=frozenset(room.lamps),
                sensors=frozenset(sensor.id for sensor in room.sensors),
            )
            for room in view.rooms
        }
        # Each change starts from the plan that the one before has saved.
        self._lock = asyncio.Lock()

    async def put_room(self, room: FloorplanRoom) -> FloorplanRoom:
        """Add the room or replace the one with its id. The last change of a room wins."""
        await self._change(lambda plan: plan.put(room, self._equipment))
        return room

    async def remove_room(self, room: str) -> None:
        await self._change(lambda plan: plan.remove(room))

    async def replace(self, rooms: Iterable[FloorplanRoom]) -> Floorplan:
        """Start over with these rooms, for instance from a new suggestion."""
        plan = floorplan_of(rooms, self._equipment)
        return await self._change(lambda _plan: plan)

    async def _change(self, edit: Callable[[Floorplan], Floorplan]) -> Floorplan:
        async with self._lock:
            plan = edit(self._view.floorplan)
            if plan != self._view.floorplan:
                await self._store.save(plan)
                self._view.show_floorplan(plan)
            return plan


class RoomControl:
    """Ask the engine for a scene, lights-out, a pause or a mode in one room.

    The engine decides. Screens see the outcome in the lamps and the room status.
    """

    def __init__(self, rooms: Iterable[RoomInfo], requests: RoomRequests) -> None:
        self._rooms = {room.id: room for room in rooms}
        self._requests = requests

    async def apply_scene(self, room: str, scene: str) -> None:
        if scene not in self._room(room).scenes:
            raise SceneNotFound(f"{room} has no scene {scene}")
        await self._requests.send(room, SceneRequestedEvent(scene))

    async def turn_off(self, room: str) -> None:
        await self._send(room, OffRequestedEvent())

    async def pause(self, room: str) -> None:
        """Keep the current scene for the room's pause_for."""
        await self._send(room, PauseAutomaticScenesEvent())

    async def resume(self, room: str) -> None:
        await self._send(room, ResumeAutomaticScenesEvent())

    async def set_mode(self, room: str, mode: str | None) -> None:
        """Select a configured mode, or return to the schedule with None."""
        if mode is not None and mode not in self._room(room).modes:
            raise ModeNotFound(f"{room} has no mode {mode}")
        await self._send(room, ModeEvent(mode))

    async def _send(self, room: str, request: RoomRequest) -> None:
        self._room(room)
        await self._requests.send(room, request)

    def _room(self, room: str) -> RoomInfo:
        info = self._rooms.get(room)
        if info is None:
            raise RoomNotFound(f"There is no room {room}")
        return info
