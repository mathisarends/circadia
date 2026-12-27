from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from itertools import chain
from typing import Self

from .devices import Device
from .errors import HomeRejectedError
from .ids import RoomId
from .light import Phase, SunTimes
from .rooms import Door, Room, WaitingRoom


@dataclass(frozen=True, slots=True)
class RoomClimate:
    temperature: float | None
    humidity: float | None
    advice: str


@dataclass(frozen=True, slots=True)
class HeatingStep:
    minute: int
    home: float
    away: float


@dataclass(frozen=True, slots=True)
class HomeChange:
    phases: tuple[Phase, ...] | None = None
    rooms: Mapping[RoomId, Room | None] = field(default_factory=dict)
    doors: tuple[Door, ...] | None = None


@dataclass(frozen=True, slots=True)
class Home:
    phases: tuple[Phase, ...]
    rooms: tuple[Room, ...]
    doors: tuple[Door, ...]
    spare: tuple[Device, ...] = ()
    waiting_rooms: tuple[WaitingRoom, ...] = ()
    sun: SunTimes | None = None
    heating: Mapping[RoomId, tuple[HeatingStep, ...]] = field(default_factory=dict)
    climate: Mapping[RoomId, RoomClimate] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_unique_ids("phase", self.phases)
        _require_unique_ids("room", (*self.rooms, *self.waiting_rooms))
        _require_unique_ids("door", self.doors)
        _require_unique_ids("device", self._devices)
        _require_lamps_in_their_rooms(self.rooms)

    @property
    def _devices(self) -> tuple[Device, ...]:
        placed = chain.from_iterable(room.devices for room in self.rooms)
        return (*placed, *self.spare)

    def with_change(self, change: HomeChange) -> Self:
        rooms = {room.id: room for room in self.rooms} | dict(change.rooms)
        return replace(
            self,
            phases=self.phases if change.phases is None else change.phases,
            rooms=tuple(room for room in rooms.values() if room is not None),
            doors=self.doors if change.doors is None else change.doors,
            spare=(),
            waiting_rooms=(),
        )


def _require_unique_ids(
    kind: str, things: Iterable[Phase | Room | WaitingRoom | Door | Device]
) -> None:
    uses = Counter(thing.id for thing in things)
    repeated = sorted(thing_id for thing_id, count in uses.items() if count > 1)
    if repeated:
        raise HomeRejectedError(f"Each {kind} needs its own id, repeated: {repeated}")


def _require_lamps_in_their_rooms(rooms: Iterable[Room]) -> None:
    for room in rooms:
        for lamp in room.lamps:
            if lamp.room_id != room.id:
                raise HomeRejectedError(
                    f"Hue keeps {lamp.name} in another room than {room.name}"
                )
