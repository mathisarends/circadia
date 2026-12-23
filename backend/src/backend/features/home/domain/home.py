from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import chain

from backend.features.home.domain.devices import Device
from backend.features.home.domain.errors import InconsistentHomeError
from backend.features.home.domain.light import Phase
from backend.features.home.domain.rooms import Door, Room


@dataclass(frozen=True, slots=True)
class Home:
    phases: tuple[Phase, ...]
    rooms: tuple[Room, ...]
    occupied_room_id: str
    doors: tuple[Door, ...]
    spare: tuple[Device, ...]

    def __post_init__(self) -> None:
        _require_unique_ids("phase", self.phases)
        _require_unique_ids("room", self.rooms)
        _require_unique_ids("door", self.doors)
        _require_unique_ids("device", self._devices)
        _require_occupied_room(self.occupied_room_id, self.rooms)

    @property
    def _devices(self) -> tuple[Device, ...]:
        placed = chain.from_iterable(room.devices for room in self.rooms)
        return (*placed, *self.spare)


def _require_unique_ids(kind: str, things: Iterable[Phase | Room | Door | Device]) -> None:
    uses = Counter(thing.id for thing in things)
    repeated = sorted(thing_id for thing_id, count in uses.items() if count > 1)
    if repeated:
        raise InconsistentHomeError(f"Each {kind} needs its own id, repeated: {repeated}")


def _require_occupied_room(room_id: str, rooms: Iterable[Room]) -> None:
    if all(room.id != room_id for room in rooms):
        raise InconsistentHomeError(f"There is no occupied room {room_id!r}")
