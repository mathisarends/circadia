import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from hashlib import sha256
from itertools import chain
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import JsonValue, ValidationError

from circadia.config.compact import DEFAULT_SCENES, expanded
from circadia.config.home import Ids
from circadia.config.problems import Place, Problem, Source, suggest

_ADDRESS = re.compile("0x[0-9a-f]{16}")


@dataclass(frozen=True, slots=True)
class Named:
    source: Source
    data: Mapping[str, JsonValue]

    @property
    def file(self) -> str:
        return self.source.file

    def line(self, place: Place) -> int:
        return self.source.line(place)


def look_up(source: Source) -> tuple[Named, list[Problem]]:
    lookup = _Lookup(source)
    with_ids = expanded(source)
    if "hardware" in source.data:
        scenes = with_ids.setdefault("scenes", {})
        if isinstance(scenes, dict):
            with_ids["scenes"] = {**DEFAULT_SCENES, **scenes}
    lookup.swap_names(with_ids)
    return Named(source, with_ids), lookup.problems


def unused_ids(source: Source) -> list[tuple[str, ...]]:
    lookup = _Lookup(source)
    lookup.swap_names(expanded(source))
    places: list[tuple[str, ...]] = []
    for kind, table in lookup.ids:
        places.extend(_unused(("ids", kind), table, lookup.used))
    return places


def _unused(
    place: tuple[str, ...], entry: object, used: Collection[Place]
) -> list[tuple[str, ...]]:
    if not isinstance(entry, Mapping):
        return [] if place in used else [place]
    unused_inside = [
        _unused((*place, name), item, used) for name, item in entry.items()
    ]
    wholly_unused = all(
        gone == [(*place, name)]
        for gone, name in zip(unused_inside, entry, strict=True)
    )
    if unused_inside and wholly_unused:
        return [place]
    return list(chain.from_iterable(unused_inside))


@dataclass(frozen=True, slots=True)
class _Kind:
    what: str
    app: str
    table: str


_HUE_ROOM = _Kind("Hue room", "Hue", "hue_rooms")
_LAMP = _Kind("lamp", "Hue", "hue_lamps")
_SCENE = _Kind("Hue scene", "Hue", "hue_scenes")
_SENSOR = _Kind("device", "Zigbee2MQTT", "zigbee")


class _Lookup:
    def __init__(self, source: Source) -> None:
        self._source = source
        self.problems: list[Problem] = []
        self.used: set[Place] = set()
        try:
            self.ids = Ids.model_validate(source.data.get("ids") or {})
            self._ids_valid = True
        except ValidationError:
            self.ids = Ids()
            self._ids_valid = False

    def swap_names(self, data: dict[str, JsonValue]) -> None:
        rooms = data.get("rooms")
        if isinstance(rooms, dict):
            for name, room in rooms.items():
                if isinstance(room, dict):
                    self._room(("rooms", name), room)

    def _room(self, place: Place, room: dict[str, JsonValue]) -> None:
        hue_room = room.get("hue_room")
        self._swap(room, "hue_room", place, table=(_HUE_ROOM.table,), kind=_HUE_ROOM)
        for group, key, kind in (
            ("lamps", "hue", _LAMP),
            ("sensors", "zigbee", _SENSOR),
            ("thermostats", "zigbee", _SENSOR),
        ):
            for alias, entry in _entries(room.get(group)):
                if isinstance(entry, dict):
                    self._swap(
                        entry,
                        key,
                        (*place, group, alias),
                        table=(kind.table,),
                        kind=kind,
                    )
        scenes = room.get("hue_scenes")
        if not isinstance(scenes, dict):
            return
        for alias in scenes:
            if not isinstance(hue_room, str):
                self._complain(
                    (*place, "hue_scenes", alias), "Name the Hue room in hue_room."
                )
            table = ("hue_scenes", hue_room if isinstance(hue_room, str) else "")
            self._swap(scenes, alias, (*place, "hue_scenes"), table=table, kind=_SCENE)

    def _swap(
        self,
        entry: dict[str, JsonValue],
        key: str,
        place: Place,
        *,
        table: tuple[str, ...],
        kind: _Kind,
    ) -> None:
        name = entry.get(key)
        if not isinstance(name, str):
            return
        known = self.ids.table(*table)
        found = known.get(name)
        if found is None:
            self._complain((*place, key), _unknown(name, known, kind))
            found = _stand_in_id(kind, name)
        else:
            self.used.add(("ids", *table, name))
        entry[key] = str(found)

    def _complain(self, place: Place, message: str) -> None:
        if self._ids_valid and all(known.place != place for known in self.problems):
            self.problems.append(
                Problem(self._source.file, self._source.line(place), place, message)
            )


def _entries(group: object) -> list[tuple[str, object]]:
    return list(group.items()) if isinstance(group, dict) else []


def _unknown(name: str, table: Mapping[str, object], kind: _Kind) -> str:
    if _is_id(name):
        return f"Write the name that {kind.app} shows. Its ID belongs under ids."
    message = (
        f'There is no {kind.what} "{name}" under ids. circadia sync adds new ones.'
    )
    return suggest(message, name, table)


def _is_id(text: str) -> bool:
    if _ADDRESS.fullmatch(text):
        return True
    try:
        UUID(text)
    except ValueError:
        return False
    return True


def _stand_in_id(kind: _Kind, name: str) -> UUID | str:
    if kind is _SENSOR:
        return f"0x{sha256(name.encode()).hexdigest()[:16]}"
    return uuid5(NAMESPACE_URL, f"circadia:{kind.what}:{name}")
